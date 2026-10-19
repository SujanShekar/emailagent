from datetime import datetime
import logging
from typing import Optional, Tuple
import sqlcipher3

from app.parsing.models import ParsedTransaction

logger = logging.getLogger(__name__)


def _normalize_name(name: str) -> str:
    """Normalize merchant names for comparison (e.g., 'Swiggy UPI' -> 'swiggy')."""
    return "".join(c for c in name.lower() if c.isalnum())


def check_and_handle_duplicate(
    conn: sqlcipher3.Connection,
    tx: ParsedTransaction,
) -> Tuple[bool, Optional[str]]:
    """
    Check if the transaction is a duplicate based on:
    1. Exact source message ID
    2. Exact reference_id (order ID / transaction ID)
    3. Matching amount + date (within 2-day window) + merchant similarity

    Returns (is_duplicate, existing_transaction_id).
    """
    # 1. Check exact source message ID
    row = conn.execute(
        "SELECT id FROM transactions WHERE source_message_id = ?;",
        (tx.source_message_id,),
    ).fetchone()
    if row:
        return True, row["id"]

    # 2. Check reference_id (if available)
    if tx.reference_id:
        row = conn.execute(
            "SELECT id, confidence FROM transactions WHERE reference_id = ?;",
            (tx.reference_id,),
        ).fetchone()
        if row:
            logger.info(f"Deduplicated transaction based on reference_id '{tx.reference_id}' (matches ID {row['id']}).")
            return True, row["id"]

    # 3. Check amount + date window + merchant
    if tx.date and tx.amount > 0:
        candidates = conn.execute(
            """
            SELECT t.id, t.amount, t.date, t.confidence, m.normalized_name
            FROM transactions t
            LEFT JOIN merchants m ON t.merchant_id = m.id
            WHERE abs(t.amount - ?) < 0.01
              AND t.direction = ?;
            """,
            (tx.amount, tx.direction),
        ).fetchall()

        tx_norm = _normalize_name(tx.merchant_name)

        for cand in candidates:
            cand_date_str = cand["date"]
            # Check date proximity (within 2 days)
            try:
                d1 = datetime.fromisoformat(cand_date_str[:10])
                d2 = datetime.fromisoformat(tx.date[:10])
                day_diff = abs((d1 - d2).days)
            except Exception:
                day_diff = 0 if cand_date_str[:10] == tx.date[:10] else 999

            if day_diff <= 2:
                # Compare merchant names
                cand_norm = _normalize_name(cand["normalized_name"] or "")
                if tx_norm in cand_norm or cand_norm in tx_norm or not cand_norm:
                    logger.info(
                        f"Deduplicated transaction based on amount ({tx.amount}), date window ({tx.date} vs {cand_date_str}), and merchant '{tx.merchant_name}'."
                    )
                    return True, cand["id"]

    return False, None
