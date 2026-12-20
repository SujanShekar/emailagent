import asyncio
from datetime import datetime, timezone
import logging
from typing import Any, Dict, List, Optional
import httpx

from app.auth.keychain import get_refresh_token, get_imap_credentials
from app.db.connection import get_db
from app.db.schema import record_audit
from app.sync.gmail_client import GmailAuthRequiredError, GmailClient
from app.sync.imap_client import ImapClient

logger = logging.getLogger(__name__)

# Query pre-filter per Section 4 Stage A with noise exclusions
DEFAULT_PAYMENT_CANDIDATE_QUERY = (
    '(category:purchases OR subject:(receipt OR invoice OR "payment" OR debited OR credited OR '
    '"transaction alert" OR "order confirmation" OR subscription OR bill OR '
    'balance OR "closing balance" OR "bank balance" OR statement OR '
    '"mutual fund" OR valuation OR portfolio OR liquid) '
    'OR (has:attachment (filename:pdf OR filename:xls OR filename:xlsx OR filename:csv))) '
    '-category:promotions -subject:"password reset" -subject:"security alert" -subject:"verify your email"'
)


class SyncEngine:
    """
    Manages Gmail synchronization:
    - Initial historical backfill of candidate payment emails
    - 10-minute incremental polling via users.history.list
    - 404 historyId expiry fallback
    """
    def __init__(self):
        self.client = GmailClient()
        self.lock = asyncio.Lock()
        self.activity: str = "idle"  # idle, backfilling, polling, error
        self.progress_message: str = "Ready"
        self.last_error: Optional[str] = None
        self.next_poll_at: Optional[datetime] = None

    def get_status(self) -> Dict[str, Any]:
        """Fetch current live sync status from database and engine memory."""
        with get_db() as conn:
            row = conn.execute(
                """
                SELECT history_id, last_synced_at, backfill_status,
                       candidate_count, processed_count, last_error
                FROM sync_state WHERE id = 1;
                """
            ).fetchone()

            total_candidates = conn.execute("SELECT count(*) FROM candidate_emails;").fetchone()[0]

        prov, imap_user, _, _, _, _ = get_imap_credentials()
        has_imap = bool(imap_user)
        has_oauth = get_refresh_token() is not None
        has_auth = has_imap or has_oauth
        auth_mode = "imap" if has_imap else ("oauth" if has_oauth else "none")

        return {
            "authenticated": has_auth,
            "auth_mode": auth_mode,
            "provider": prov if has_imap else "gmail",
            "activity": self.activity,
            "progress_message": self.progress_message,
            "backfill_status": row["backfill_status"] if row else "not_started",
            "history_id": row["history_id"] if row else None,
            "last_synced_at": row["last_synced_at"] if row else None,
            "candidate_count": total_candidates,
            "processed_count": row["processed_count"] if row else 0,
            "last_error": self.last_error or (row["last_error"] if row else None),
            "next_poll_at": self.next_poll_at.isoformat() if self.next_poll_at else None,
        }

    async def run_imap_sync(self) -> int:
        """Sync candidate payment emails using unified IMAP (Gmail, Outlook, Yahoo)."""
        prov, user, pwd, srv, port, _ = get_imap_credentials()
        if not user or not pwd:
            logger.info("IMAP sync skipped: No IMAP credentials found.")
            return 0

        async with self.lock:
            self.activity = "backfilling"
            self.progress_message = f"Scanning {prov.capitalize()} mailbox via secure IMAP..."
            self.last_error = None

            try:
                with get_db() as conn:
                    conn.execute("UPDATE sync_state SET backfill_status = 'running', last_error = NULL WHERE id = 1;")

                client = ImapClient(provider=prov, username=user, password=pwd, server=srv, port=port)
                message_ids = await asyncio.to_thread(client.search_candidate_message_ids, 250)

                new_count = 0
                with get_db() as conn:
                    for m_id in message_ids:
                        cur = conn.execute(
                            """
                            INSERT OR IGNORE INTO candidate_emails (message_id, thread_id, status)
                            VALUES (?, ?, 'PENDING');
                            """,
                            (f"imap_{m_id}", f"thread_{m_id}"),
                        )
                        if cur.rowcount > 0:
                            new_count += 1

                now_iso = datetime.now(timezone.utc).isoformat()
                with get_db() as conn:
                    total_count = conn.execute("SELECT count(*) FROM candidate_emails;").fetchone()[0]
                    conn.execute(
                        """
                        UPDATE sync_state
                        SET last_synced_at = ?,
                            backfill_status = 'completed',
                            candidate_count = ?,
                            last_error = NULL,
                            updated_at = CURRENT_TIMESTAMP
                        WHERE id = 1;
                        """,
                        (now_iso, total_count),
                    )

                self.activity = "idle"
                self.progress_message = f"IMAP sync complete. Discovered {new_count} new candidate emails ({total_count} total)."
                record_audit("sync", f"IMAP sync completed ({prov}). Found {new_count} new emails.")
                return new_count

            except Exception as e:
                logger.exception("Error during IMAP sync")
                self.activity = "error"
                self.last_error = f"IMAP sync failed: {str(e)}"
                self.progress_message = f"Error during IMAP sync: {str(e)}"
                with get_db() as conn:
                    conn.execute("UPDATE sync_state SET backfill_status = 'failed', last_error = ? WHERE id = 1;", (str(e),))
                return 0

    async def run_backfill(self, max_pages: int = 15) -> int:
        """
        Fetch historical candidate payment emails using the Gmail pre-filter query.
        Stores message IDs in candidate_emails table and initializes history_id.
        """
        if not get_refresh_token():
            logger.info("Sync skipped: No Gmail account connected.")
            return 0

        async with self.lock:
            self.activity = "backfilling"
            self.progress_message = "Starting historical backfill..."
            self.last_error = None

            try:
                # Update backfill_status in DB
                with get_db() as conn:
                    conn.execute("UPDATE sync_state SET backfill_status = 'running', last_error = NULL WHERE id = 1;")

                # 1. Fetch current profile to record baseline historyId
                profile = await self.client.get_profile()
                baseline_history_id = profile.get("historyId")

                # 2. Page through candidate search results
                page_token: Optional[str] = None
                total_discovered = 0
                page_count = 0

                while page_count < max_pages:
                    page_count += 1
                    self.progress_message = f"Querying payment emails (page {page_count})..."

                    resp = await self.client.list_messages(
                        query=DEFAULT_PAYMENT_CANDIDATE_QUERY,
                        max_results=100,
                        page_token=page_token,
                    )

                    messages = resp.get("messages", [])
                    if not messages:
                        break

                    # Insert discovered messages into database
                    with get_db() as conn:
                        for msg in messages:
                            conn.execute(
                                """
                                INSERT OR IGNORE INTO candidate_emails (message_id, thread_id, status)
                                VALUES (?, ?, 'PENDING');
                                """,
                                (msg["id"], msg.get("threadId")),
                            )

                    total_discovered += len(messages)
                    self.progress_message = f"Found {total_discovered} candidate emails so far..."

                    page_token = resp.get("nextPageToken")
                    if not page_token:
                        break

                now_iso = datetime.now(timezone.utc).isoformat()
                with get_db() as conn:
                    # Count total stored
                    total_count = conn.execute("SELECT count(*) FROM candidate_emails;").fetchone()[0]
                    conn.execute(
                        """
                        UPDATE sync_state
                        SET history_id = ?,
                            last_synced_at = ?,
                            backfill_status = 'completed',
                            candidate_count = ?,
                            last_error = NULL,
                            updated_at = CURRENT_TIMESTAMP
                        WHERE id = 1;
                        """,
                        (baseline_history_id, now_iso, total_count),
                    )

                record_audit("sync", f"Initial backfill completed. Discovered {total_discovered} candidate emails.")
                self.activity = "idle"
                self.progress_message = f"Backfill complete. {total_count} candidate emails queued."
                logger.info(f"Backfill finished: {total_discovered} candidate payment emails discovered.")
                return total_discovered

            except GmailAuthRequiredError as e:
                self.activity = "error"
                self.last_error = str(e)
                self.progress_message = "Authentication required to sync."
                with get_db() as conn:
                    conn.execute("UPDATE sync_state SET backfill_status = 'failed', last_error = ? WHERE id = 1;", (str(e),))
                return 0

            except Exception as e:
                logger.exception("Error during backfill sync")
                self.activity = "error"
                self.last_error = f"Backfill failed: {str(e)}"
                self.progress_message = f"Error during backfill: {str(e)}"
                with get_db() as conn:
                    conn.execute("UPDATE sync_state SET backfill_status = 'failed', last_error = ? WHERE id = 1;", (str(e),))
                return 0

    async def run_incremental_poll(self) -> int:
        """
        Poll Gmail for updates using users.history.list(startHistoryId=...).
        Falls back to date-bounded search if historyId has expired (HTTP 404).
        """
        if not get_refresh_token():
            return 0

        # If backfill hasn't completed yet, run backfill first
        with get_db() as conn:
            row = conn.execute("SELECT backfill_status, history_id, last_synced_at FROM sync_state WHERE id = 1;").fetchone()
            backfill_status = row["backfill_status"] if row else "not_started"
            history_id = row["history_id"] if row else None
            last_synced_at = row["last_synced_at"] if row else None

        if backfill_status != "completed" or not history_id:
            logger.info("Backfill not completed yet. Triggering backfill first.")
            return await self.run_backfill()

        async with self.lock:
            self.activity = "polling"
            self.progress_message = "Checking for new emails via Gmail history..."
            self.last_error = None

            try:
                new_messages_count = 0
                page_token: Optional[str] = None
                latest_history_id = history_id

                while True:
                    try:
                        resp = await self.client.list_history(
                            start_history_id=history_id,
                            page_token=page_token,
                            max_results=100,
                        )
                    except httpx.HTTPStatusError as e:
                        if e.response.status_code == 404:
                            # Section 3: "If historyId is too old (HTTP 404): fall back to a date-bounded search and resync"
                            logger.warning("History ID too old (404). Running date-bounded resync fallback.")
                            return await self._run_date_bounded_fallback(last_synced_at)
                        raise

                    history_records = resp.get("history", [])
                    latest_history_id = resp.get("historyId", latest_history_id)

                    with get_db() as conn:
                        for record in history_records:
                            for item in record.get("messagesAdded", []):
                                msg = item.get("message")
                                if msg:
                                    conn.execute(
                                        """
                                        INSERT OR IGNORE INTO candidate_emails (message_id, thread_id, status)
                                        VALUES (?, ?, 'PENDING');
                                        """,
                                        (msg["id"], msg.get("threadId")),
                                    )
                                    new_messages_count += 1

                    page_token = resp.get("nextPageToken")
                    if not page_token:
                        break

                now_iso = datetime.now(timezone.utc).isoformat()
                with get_db() as conn:
                    total_count = conn.execute("SELECT count(*) FROM candidate_emails;").fetchone()[0]
                    conn.execute(
                        """
                        UPDATE sync_state
                        SET history_id = ?,
                            last_synced_at = ?,
                            candidate_count = ?,
                            last_error = NULL,
                            updated_at = CURRENT_TIMESTAMP
                        WHERE id = 1;
                        """,
                        (latest_history_id, now_iso, total_count),
                    )

                if new_messages_count > 0:
                    record_audit("sync", f"Incremental poll completed. Added {new_messages_count} new messages.")

                self.activity = "idle"
                self.progress_message = (
                    f"Sync up to date. Added {new_messages_count} new emails."
                    if new_messages_count > 0
                    else "Sync up to date. No new payment emails."
                )
                logger.info(f"Incremental poll complete. Found {new_messages_count} new messages.")
                return new_messages_count

            except Exception as e:
                logger.exception("Error during incremental poll")
                self.activity = "error"
                self.last_error = f"Incremental sync error: {str(e)}"
                self.progress_message = f"Sync failed: {str(e)}"
                with get_db() as conn:
                    conn.execute("UPDATE sync_state SET last_error = ? WHERE id = 1;", (str(e),))
                return 0

    async def _run_date_bounded_fallback(self, last_synced_at: Optional[str]) -> int:
        """Fallback query when historyId is too old (HTTP 404)."""
        self.progress_message = "History expired. Running date-bounded resync..."
        date_filter = ""
        if last_synced_at:
            try:
                dt = datetime.fromisoformat(last_synced_at.replace("Z", "+00:00"))
                epoch_sec = int(dt.timestamp())
                date_filter = f" after:{epoch_sec}"
            except Exception:
                pass

        query = f"({DEFAULT_PAYMENT_CANDIDATE_QUERY}){date_filter}"
        resp = await self.client.list_messages(query=query, max_results=100)
        messages = resp.get("messages", [])

        with get_db() as conn:
            for msg in messages:
                conn.execute(
                    """
                    INSERT OR IGNORE INTO candidate_emails (message_id, thread_id, status)
                    VALUES (?, ?, 'pending');
                    """,
                    (msg["id"], msg.get("threadId")),
                )

        profile = await self.client.get_profile()
        now_iso = datetime.now(timezone.utc).isoformat()

        with get_db() as conn:
            total_count = conn.execute("SELECT count(*) FROM candidate_emails;").fetchone()[0]
            conn.execute(
                """
                UPDATE sync_state
                SET history_id = ?,
                    last_synced_at = ?,
                    candidate_count = ?,
                    last_error = NULL
                WHERE id = 1;
                """,
                (profile.get("historyId"), now_iso, total_count),
            )

        self.activity = "idle"
        self.progress_message = f"Date-bounded resync complete. Found {len(messages)} messages."
        return len(messages)


sync_engine = SyncEngine()
