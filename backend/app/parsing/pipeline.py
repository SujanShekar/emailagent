import base64
import logging
from typing import Dict, Optional, Union
import uuid
import sqlcipher3

from app.db.connection import get_db
from app.db.schema import record_audit
from app.parsing.deduplicator import check_and_handle_duplicate
from app.parsing.generic_extractor import generic_extractor
from app.parsing.models import EmailContext, ParsedTransaction
from app.parsing.normalizer import normalize_raw_email
# Import templates so they register into registry
import app.parsing.templates
from app.parsing.registry import registry
from app.sync.gmail_client import GmailClient

logger = logging.getLogger(__name__)


def _get_or_create_merchant(conn: sqlcipher3.Connection, name: str, default_category: Optional[str] = None) -> int:
    """Get existing merchant ID or insert new merchant into merchants table."""
    norm_name = name.strip()
    row = conn.execute("SELECT id FROM merchants WHERE normalized_name = ?;", (norm_name,)).fetchone()
    if row:
        return row["id"]

    cursor = conn.execute(
        "INSERT INTO merchants (normalized_name, default_category) VALUES (?, ?);",
        (norm_name, default_category),
    )
    return cursor.lastrowid


def parse_email_message(raw_content: Union[bytes, str], message_id: str = "") -> Optional[ParsedTransaction]:
    """
    Parse an email strictly in memory.
    Evaluates:
      Stage B: Merchant template parsers (Swiggy, Uber, Spotify)
      Stage C: Generic fallback extractor
    Immediately discards the raw email body from memory.
    """
    # 1. Normalize in memory
    ctx = normalize_raw_email(raw_content, message_id=message_id)

    parsed_tx: Optional[ParsedTransaction] = None

    try:
        # 2. Stage B: Try specific merchant templates
        parsed_tx = registry.match_and_parse(ctx)

        # 3. Stage C: Try generic extractor fallback if no template matched
        if not parsed_tx:
            parsed_tx = generic_extractor.parse(ctx)

    finally:
        # Crucial Security Constraint: Discard raw email body and soup immediately
        del ctx

    return parsed_tx


def save_transaction_to_db(conn: sqlcipher3.Connection, tx: ParsedTransaction) -> Optional[str]:
    """
    Save extracted transaction to database if not a duplicate.
    Returns transaction_id if inserted, None if duplicate/discarded.
    """
    # Check deduplication
    is_dup, existing_id = check_and_handle_duplicate(conn, tx)
    if is_dup:
        return None

    # Get or create merchant
    merchant_id = _get_or_create_merchant(conn, tx.merchant_name, tx.category)

    # Generate new UUID for transaction
    tx_id = str(uuid.uuid4())

    conn.execute(
        """
        INSERT INTO transactions (
            id, amount, currency, direction, merchant_id, category,
            date, payment_method, reference_id, source_message_id,
            confidence, verified
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
        """,
        (
            tx_id,
            tx.amount,
            tx.currency,
            tx.direction,
            merchant_id,
            tx.category,
            tx.date or "1970-01-01",
            tx.payment_method,
            tx.reference_id,
            tx.source_message_id,
            tx.confidence,
            tx.verified,
        ),
    )

    logger.info(f"Saved transaction {tx_id}: {tx.merchant_name} {tx.currency} {tx.amount} (parser: {tx.parser_name})")
    return tx_id


async def process_queued_candidate_emails(batch_size: int = 50) -> Dict[str, int]:
    """
    Fetch raw messages for pending candidate emails, run through the parsing pipeline in memory,
    save extracted transactions, and update candidate_emails status to 'processed'.
    """
    client = GmailClient()
    stats = {"processed": 0, "extracted": 0, "ignored": 0}

    with get_db() as conn:
        # Atomic claim: fetch up to batch_size pending candidate IDs and immediately mark them as 'PROCESSING'
        pending_rows = conn.execute(
            "SELECT message_id FROM candidate_emails WHERE status IN ('PENDING', 'pending') LIMIT ?;",
            (batch_size,),
        ).fetchall()
        if pending_rows:
            claimed_ids = [r["message_id"] for r in pending_rows]
            placeholders = ",".join("?" for _ in claimed_ids)
            conn.execute(
                f"UPDATE candidate_emails SET status = 'PROCESSING' WHERE message_id IN ({placeholders});",
                claimed_ids,
            )

    if not pending_rows:
        return stats

    for row in pending_rows:
        msg_id = row["message_id"]
        stats["processed"] += 1

        try:
            # Fetch raw RFC 2822 email from Gmail
            resp = await client._execute_request("GET", f"messages/{msg_id}", params={"format": "raw"})
            raw_base64 = resp.get("raw")

            if not raw_base64:
                with get_db() as conn:
                    conn.execute("UPDATE candidate_emails SET status = 'COMPLETED' WHERE message_id = ?;", (msg_id,))
                stats["ignored"] += 1
                continue

            raw_bytes = base64.urlsafe_b64decode(raw_base64.encode("ASCII"))

            # Parse strictly in memory
            tx = parse_email_message(raw_bytes, message_id=msg_id)

            # Discard raw bytes from memory immediately
            del raw_bytes

            with get_db() as conn:
                if tx:
                    save_transaction_to_db(conn, tx)
                    stats["extracted"] += 1
                else:
                    # Non-financial email
                    stats["ignored"] += 1

                # Update parser status from PENDING to COMPLETED as requested
                conn.execute("UPDATE candidate_emails SET status = 'COMPLETED' WHERE message_id = ?;", (msg_id,))

                # Increment processed_count in sync_state
                conn.execute("UPDATE sync_state SET processed_count = processed_count + 1 WHERE id = 1;")

        except Exception as e:
            logger.warning(f"Error processing candidate email {msg_id}: {e}")
            with get_db() as conn:
                conn.execute("UPDATE candidate_emails SET status = 'ERROR' WHERE message_id = ?;", (msg_id,))

    record_audit(
        "parse",
        f"Processed batch of {stats['processed']} emails: {stats['extracted']} transactions extracted, {stats['ignored']} ignored.",
    )
    return stats
