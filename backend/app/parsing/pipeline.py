import asyncio
import base64
import logging
from typing import Dict, List, Optional, Union
import uuid
import sqlcipher3

from app.db.connection import get_db
from app.db.schema import record_audit
from app.parsing.bank_balance_extractor import bank_balance_extractor
from app.parsing.deduplicator import check_and_handle_duplicate
from app.parsing.generic_extractor import generic_extractor
from app.parsing.models import BankAccountBalance, EmailContext, MutualFundHolding, ParsedTransaction
from app.parsing.mutual_fund_extractor import mutual_fund_extractor
from app.parsing.normalizer import normalize_raw_email
# Import templates so they register into registry
import app.parsing.templates
from app.parsing.registry import registry
from app.sync.gmail_client import GmailClient
from app.sync.imap_client import ImapClient
from app.auth.keychain import get_imap_credentials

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


def parse_email_message(raw_content: Union[bytes, str, EmailContext], message_id: str = "") -> Optional[ParsedTransaction]:
    """
    Parse an email strictly in memory.
    Evaluates:
      Stage B: Merchant template parsers (Swiggy, Uber, Spotify)
      Stage C: Generic fallback extractor
    Immediately discards the raw email body from memory.
    """
    # 1. Normalize in memory (handles text, HTML, and in-memory PDF attachments)
    if isinstance(raw_content, EmailContext):
        ctx = raw_content
    else:
        ctx = normalize_raw_email(raw_content, message_id=message_id)

    parsed_tx: Optional[ParsedTransaction] = None

    try:
        # 2. Stage B: Try specific merchant templates
        parsed_tx = registry.match_and_parse(ctx)

        # 3. Stage C: Try generic extractor fallback if no template matched
        if not parsed_tx:
            parsed_tx = generic_extractor.parse(ctx)

        # Attach sender_email and subject metadata if transaction parsed
        if parsed_tx:
            parsed_tx.sender_email = ctx.from_address
            parsed_tx.subject = ctx.subject

    finally:
        # Crucial Security Constraint: Discard raw email body and soup immediately
        del ctx

    return parsed_tx


def parse_financial_document(raw_content: Union[bytes, str, EmailContext], message_id: str = "") -> Dict[str, object]:
    """
    Unified in-memory parser for text, HTML, PDF, Excel/CSV, and image emails.
    Extracts:
      - bank_balances: List[BankAccountBalance] (multi-account / multi-bank + reconciliation)
      - mutual_funds: List[MutualFundHolding] (liquid assets & other mutual fund valuations)
      - transaction: Optional[ParsedTransaction] (standard receipt/payment fallback)
      - requires_ocr: bool
    Discards raw content from memory immediately after parsing.
    """
    ctx = raw_content if isinstance(raw_content, EmailContext) else normalize_raw_email(raw_content, message_id=message_id)
    try:
        bank_balances = bank_balance_extractor.parse(ctx)
        mutual_funds = mutual_fund_extractor.parse(ctx)
        tx = parse_email_message(ctx, message_id=ctx.message_id) if (not bank_balances and not mutual_funds) else None
        return {
            "bank_balances": bank_balances,
            "mutual_funds": mutual_funds,
            "transaction": tx,
            "requires_ocr": ctx.requires_ocr,
            "attachments": list(ctx.attachment_names),
        }
    finally:
        del ctx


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
            sender_email, subject, confidence, verified
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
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
            tx.sender_email,
            tx.subject,
            tx.confidence,
            tx.verified,
        ),
    )

    logger.info(f"Saved transaction {tx_id}: {tx.merchant_name} (parser: {tx.parser_name})")
    return tx_id


def save_bank_balance_to_db(conn: sqlcipher3.Connection, bal: BankAccountBalance) -> Optional[str]:
    """
    Save an extracted bank balance snapshot to the database if not a duplicate.
    Returns balance row ID if inserted, None if duplicate.
    """
    bal_id = str(uuid.uuid4())
    is_rec_int: Optional[int] = None
    if bal.is_reconciled is True:
        is_rec_int = 1
    elif bal.is_reconciled is False:
        is_rec_int = 0

    cursor = conn.execute(
        """
        INSERT OR IGNORE INTO bank_balances (
            id, bank_name, account_number, account_type,
            opening_balance, total_debits, total_credits,
            closing_balance, calculated_closing_balance, is_reconciled,
            currency, as_of_date, source_message_id, source_file
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
        """,
        (
            bal_id,
            bal.bank_name.strip() or "Unknown Bank",
            bal.account_number.strip() or "N/A",
            bal.account_type,
            bal.opening_balance,
            bal.total_debits,
            bal.total_credits,
            bal.closing_balance,
            bal.calculated_closing_balance,
            is_rec_int,
            bal.currency or "INR",
            bal.as_of_date or "",
            bal.source_message_id or "",
            bal.source_file,
        ),
    )
    if cursor.rowcount == 0:
        return None

    logger.info(f"Saved bank balance {bal_id} for {bal.bank_name}")
    return bal_id


def save_mf_holding_to_db(conn: sqlcipher3.Connection, holding: MutualFundHolding) -> Optional[str]:
    """
    Save an extracted mutual fund holding snapshot to the database if not a duplicate.
    Returns holding row ID if inserted, None if duplicate.
    """
    holding_id = str(uuid.uuid4())
    cursor = conn.execute(
        """
        INSERT OR IGNORE INTO mf_holdings (
            id, fund_name, amc_name, folio_number, category,
            units, nav, invested_value, current_value,
            currency, as_of_date, source_message_id, source_file
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
        """,
        (
            holding_id,
            holding.fund_name.strip() or "Unknown Fund",
            holding.amc_name,
            (holding.folio_number or "").strip(),
            holding.category or "Other",
            holding.units,
            holding.nav,
            holding.invested_value,
            holding.current_value,
            holding.currency or "INR",
            holding.as_of_date or "",
            holding.source_message_id or "",
            holding.source_file,
        ),
    )
    if cursor.rowcount == 0:
        return None

    logger.info(f"Saved mutual fund holding {holding_id} ({holding.category})")
    return holding_id


async def process_queued_candidate_emails(batch_size: int = 50) -> Dict[str, int]:
    """
    Fetch raw messages for pending/error candidate emails, run through the parsing pipeline in memory,
    save extracted bank balances, mutual fund holdings, or transactions, and update candidate_emails status.
    """
    client = GmailClient()
    stats = {"processed": 0, "extracted": 0, "ignored": 0, "bank_balances": 0, "mf_holdings": 0}

    # Prepare IMAP client if candidate emails were discovered via IMAP
    prov, imap_user, imap_pwd, imap_srv, imap_port, _ = get_imap_credentials()
    imap_client = (
        ImapClient(provider=prov or "gmail", username=imap_user, password=imap_pwd, server=imap_srv, port=imap_port)
        if imap_user and imap_pwd
        else None
    )

    with get_db() as conn:
        # Atomic claim: fetch up to batch_size pending/error candidate IDs and mark as 'PROCESSING'
        pending_rows = conn.execute(
            "SELECT message_id FROM candidate_emails WHERE status IN ('PENDING', 'pending', 'ERROR', 'error') LIMIT ?;",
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

    # Fast batch pre-fetch for any IMAP messages over a single TLS connection
    imap_claimed_ids = [r["message_id"][5:] for r in pending_rows if r["message_id"].startswith("imap_")]
    imap_fetched_map: Dict[str, bytes] = {}
    if imap_claimed_ids and imap_client:
        try:
            imap_fetched_map = await asyncio.to_thread(imap_client.fetch_messages_batch, imap_claimed_ids)
        except Exception as e:
            logger.error(f"Failed to batch fetch IMAP messages: {e}")

    for row in pending_rows:
        msg_id = row["message_id"]
        stats["processed"] += 1

        try:
            raw_bytes: Optional[bytes] = None

            if msg_id.startswith("imap_"):
                actual_imap_id = msg_id[5:]
                raw_bytes = imap_fetched_map.get(actual_imap_id)
                if not raw_bytes and imap_client:
                    # Single fetch fallback
                    raw_bytes = await asyncio.to_thread(imap_client.fetch_raw_message, actual_imap_id)
            else:
                # Fetch via Gmail API
                resp = await client._execute_request("GET", f"messages/{msg_id}", params={"format": "raw"})
                raw_base64 = resp.get("raw")
                if raw_base64:
                    raw_bytes = base64.urlsafe_b64decode(raw_base64.encode("ASCII"))

            if not raw_bytes:
                with get_db() as conn:
                    conn.execute("UPDATE candidate_emails SET status = 'COMPLETED' WHERE message_id = ?;", (msg_id,))
                stats["ignored"] += 1
                continue

            # Parse strictly in memory (including digital PDF/Excel/CSV attachments)
            ctx = normalize_raw_email(raw_bytes, message_id=msg_id)
            del raw_bytes

            bank_balances = bank_balance_extractor.parse(ctx)
            mf_holdings = mutual_fund_extractor.parse(ctx)
            tx: Optional[ParsedTransaction] = None
            if not bank_balances and not mf_holdings:
                tx = parse_email_message(ctx, message_id=msg_id)

            with get_db() as conn:
                if bank_balances or mf_holdings:
                    saved_banks = sum(1 for bal in bank_balances if save_bank_balance_to_db(conn, bal) is not None)
                    saved_mfs = sum(1 for h in mf_holdings if save_mf_holding_to_db(conn, h) is not None)
                    stats["bank_balances"] += saved_banks
                    stats["mf_holdings"] += saved_mfs
                    stats["extracted"] += 1
                    status = "COMPLETED"
                    parts = []
                    if bank_balances:
                        n_b = len(bank_balances)
                        parts.append(f"{n_b} bank account{'s' if n_b != 1 else ''}")
                    if mf_holdings:
                        n_m = len(mf_holdings)
                        parts.append(f"{n_m} fund holding{'s' if n_m != 1 else ''}")
                    snippet = ", ".join(parts)
                elif tx:
                    save_transaction_to_db(conn, tx)
                    stats["extracted"] += 1
                    status = "COMPLETED"
                    snippet = f"{tx.merchant_name} {tx.currency} {tx.amount:.2f}"
                elif ctx.has_password_protected_pdf:
                    stats["ignored"] += 1
                    status = "PASSWORD_PROTECTED"
                    snippet = f"Attachment {', '.join(ctx.attachment_names[:2]) or 'PDF'} is password protected. Add PDF password to unlock."
                elif ctx.requires_ocr:
                    stats["ignored"] += 1
                    status = "REQUIRES_OCR"
                    snippet = f"Attachment {', '.join(ctx.attachment_names[:2])} is a scanned PDF (image). Requires OCR."
                else:
                    # Non-financial email
                    stats["ignored"] += 1
                    status = "COMPLETED"
                    snippet = "No financial receipt identified"

                # Update parser status to COMPLETED / REQUIRES_OCR with snippet
                conn.execute(
                    "UPDATE candidate_emails SET status = ?, snippet = ? WHERE message_id = ?;",
                    (status, snippet, msg_id),
                )

                # Increment processed_count in sync_state
                conn.execute("UPDATE sync_state SET processed_count = processed_count + 1 WHERE id = 1;")

            del ctx

        except Exception as e:
            logger.warning(f"Error processing candidate email {msg_id}: {e}")
            with get_db() as conn:
                conn.execute("UPDATE candidate_emails SET status = 'ERROR' WHERE message_id = ?;", (msg_id,))

    record_audit(
        "parse",
        f"Processed batch of {stats['processed']} emails: {stats['extracted']} transactions extracted, {stats['ignored']} ignored.",
    )
    return stats
