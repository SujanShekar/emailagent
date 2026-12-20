from typing import Any, Dict, List, Optional
from fastapi import APIRouter, Query

from app.db.connection import get_db

router = APIRouter(prefix="/api/finance", tags=["finance"])


def _mask_account_number(account_number: Optional[str]) -> str:
    """Mask account number to expose at most the last 4 digits."""
    if not account_number:
        return "N/A"
    cleaned = account_number.strip()
    if cleaned.upper() == "N/A" or len(cleaned) <= 4:
        return cleaned
    return f"****{cleaned[-4:]}"


def _serialize_balance_row(r: Any) -> Dict[str, Any]:
    opening = r["opening_balance"]
    debits = r["total_debits"]
    credits = r["total_credits"]
    closing = r["closing_balance"]
    calc = r["calculated_closing_balance"]
    if calc is None and opening is not None and debits is not None and credits is not None:
        calc = round(opening + credits - debits, 2)

    is_rec_raw = r["is_reconciled"]
    is_reconciled: Optional[bool]
    if is_rec_raw is None:
        is_reconciled = None if calc is None else (abs(round(closing, 2) - round(calc, 2)) < 0.01)
    else:
        is_reconciled = bool(is_rec_raw)

    return {
        "id": r["id"],
        "bank_name": r["bank_name"],
        "account_number": _mask_account_number(r["account_number"]),
        "account_type": r["account_type"],
        "opening_balance": opening,
        "total_debits": debits,
        "total_credits": credits,
        "closing_balance": closing,
        "calculated_closing_balance": calc,
        "is_reconciled": is_reconciled,
        "mismatch": is_reconciled is False,
        "currency": r["currency"] or "INR",
        "as_of_date": r["as_of_date"] or None,
        "source_file": r["source_file"],
    }


@router.get("/balances")
async def get_latest_bank_balances() -> Dict[str, Any]:
    """
    Return the latest bank balance snapshot per (bank_name, account_number)
    with per-bank totals, grand total, and reconciliation status.
    """
    with get_db() as conn:
        rows = conn.execute(
            """
            SELECT id, bank_name, account_number, account_type,
                   opening_balance, total_debits, total_credits,
                   closing_balance, calculated_closing_balance, is_reconciled,
                   currency, as_of_date, source_message_id, source_file, created_at
            FROM bank_balances
            ORDER BY as_of_date DESC, created_at DESC, rowid DESC;
            """
        ).fetchall()

    latest_by_account: Dict[tuple, Dict[str, Any]] = {}
    for r in rows:
        key = (r["bank_name"], r["account_number"])
        if key not in latest_by_account:
            latest_by_account[key] = _serialize_balance_row(r)

    items = list(latest_by_account.values())

    per_bank_totals: Dict[str, Dict[str, Any]] = {}
    unreconciled_accounts: List[Dict[str, Any]] = []
    total_closing = 0.0
    total_debits = 0.0
    total_credits = 0.0
    latest_date: Optional[str] = None

    for item in items:
        total_closing += item["closing_balance"] or 0.0
        total_debits += item["total_debits"] or 0.0
        total_credits += item["total_credits"] or 0.0

        d = item["as_of_date"]
        if d and (latest_date is None or d > latest_date):
            latest_date = d

        bank = item["bank_name"]
        if bank not in per_bank_totals:
            per_bank_totals[bank] = {
                "bank_name": bank,
                "account_count": 0,
                "total_closing_balance": 0.0,
                "total_debits": 0.0,
                "total_credits": 0.0,
                "all_reconciled": True,
                "currency": item["currency"],
            }
        bt = per_bank_totals[bank]
        bt["account_count"] += 1
        bt["total_closing_balance"] = round(bt["total_closing_balance"] + (item["closing_balance"] or 0.0), 2)
        bt["total_debits"] = round(bt["total_debits"] + (item["total_debits"] or 0.0), 2)
        bt["total_credits"] = round(bt["total_credits"] + (item["total_credits"] or 0.0), 2)
        if item["is_reconciled"] is False:
            bt["all_reconciled"] = False
            unreconciled_accounts.append(
                {
                    "bank_name": bank,
                    "account_number": item["account_number"],
                    "closing_balance": item["closing_balance"],
                    "calculated_closing_balance": item["calculated_closing_balance"],
                }
            )

    summary = {
        "account_count": len(items),
        "total_closing_balance": round(total_closing, 2),
        "total_debits": round(total_debits, 2),
        "total_credits": round(total_credits, 2),
        "per_bank_totals": per_bank_totals,
        "all_reconciled": len(unreconciled_accounts) == 0,
        "unreconciled_accounts": unreconciled_accounts,
        "as_of_date": latest_date,
        "currency": items[0]["currency"] if items else "INR",
    }

    return {"summary": summary, "items": items}


@router.get("/balances/history")
async def get_bank_balance_history(
    account: str = Query(..., min_length=1, description="Account number or last 4 digits"),
    bank_name: Optional[str] = Query(default=None, description="Optional bank name filter"),
    limit: int = Query(default=100, ge=1, le=500),
) -> Dict[str, Any]:
    """Return historical balance snapshots for a single account (masked)."""
    acct_query = account.strip()
    last4 = acct_query[-4:] if len(acct_query) >= 4 else acct_query

    with get_db() as conn:
        if bank_name:
            rows = conn.execute(
                """
                SELECT id, bank_name, account_number, account_type,
                       opening_balance, total_debits, total_credits,
                       closing_balance, calculated_closing_balance, is_reconciled,
                       currency, as_of_date, source_message_id, source_file, created_at
                FROM bank_balances
                WHERE bank_name = ? AND (account_number = ? OR account_number LIKE ?)
                ORDER BY as_of_date DESC, created_at DESC, rowid DESC
                LIMIT ?;
                """,
                (bank_name.strip(), acct_query, f"%{last4}", limit),
            ).fetchall()
        else:
            rows = conn.execute(
                """
                SELECT id, bank_name, account_number, account_type,
                       opening_balance, total_debits, total_credits,
                       closing_balance, calculated_closing_balance, is_reconciled,
                       currency, as_of_date, source_message_id, source_file, created_at
                FROM bank_balances
                WHERE account_number = ? OR account_number LIKE ?
                ORDER BY as_of_date DESC, created_at DESC, rowid DESC
                LIMIT ?;
                """,
                (acct_query, f"%{last4}", limit),
            ).fetchall()

    items = [_serialize_balance_row(r) for r in rows]
    return {"account": _mask_account_number(acct_query), "count": len(items), "items": items}


@router.get("/mutual-funds")
async def get_latest_mutual_funds() -> Dict[str, Any]:
    """
    Return the latest mutual fund holding per (fund_name, folio_number)
    with liquid, other, and total valuation summary.
    """
    with get_db() as conn:
        rows = conn.execute(
            """
            SELECT id, fund_name, amc_name, folio_number, category,
                   units, nav, invested_value, current_value,
                   currency, as_of_date, source_message_id, source_file, created_at
            FROM mf_holdings
            ORDER BY as_of_date DESC, created_at DESC, rowid DESC;
            """
        ).fetchall()

    latest_by_holding: Dict[tuple, Dict[str, Any]] = {}
    for r in rows:
        key = (r["fund_name"], r["folio_number"] or "")
        if key not in latest_by_holding:
            latest_by_holding[key] = {
                "id": r["id"],
                "fund_name": r["fund_name"],
                "amc_name": r["amc_name"],
                "folio_number": r["folio_number"] or None,
                "category": r["category"] or "Other",
                "units": r["units"],
                "nav": r["nav"],
                "invested_value": r["invested_value"],
                "current_value": r["current_value"],
                "currency": r["currency"] or "INR",
                "as_of_date": r["as_of_date"] or None,
                "source_file": r["source_file"],
            }

    items = list(latest_by_holding.values())

    total_value = 0.0
    liquid_value = 0.0
    by_category: Dict[str, float] = {}
    latest_date: Optional[str] = None

    for item in items:
        val = item["current_value"] or 0.0
        cat = item["category"] or "Other"
        total_value += val
        if cat == "Liquid":
            liquid_value += val
        by_category[cat] = round(by_category.get(cat, 0.0) + val, 2)

        d = item["as_of_date"]
        if d and (latest_date is None or d > latest_date):
            latest_date = d

    total_value = round(total_value, 2)
    liquid_value = round(liquid_value, 2)
    other_value = round(total_value - liquid_value, 2)

    summary = {
        "holding_count": len(items),
        "total_value": total_value,
        "liquid_value": liquid_value,
        "other_value": other_value,
        "non_liquid_value": other_value,
        "by_category": by_category,
        "as_of_date": latest_date,
        "currency": items[0]["currency"] if items else "INR",
    }

    return {"summary": summary, "items": items}
