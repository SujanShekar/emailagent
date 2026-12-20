import logging
import re
from typing import Dict, List, Optional, Tuple

from app.parsing.models import BankAccountBalance, EmailContext

logger = logging.getLogger(__name__)

BANK_KEYWORDS = (
    "hdfc", "icici", "sbi", "state bank", "axis", "kotak", "indusind",
    "yes bank", "idfc", "pnb", "punjab national", "bob", "bank of baroda",
    "canara", "union bank", "hsbc", "citibank", "citi", "standard chartered",
    "federal bank", "rbl", "dbs", "barclays", "jpmorgan",
)

CURRENCY_MAP = {
    "₹": "INR",
    "rs": "INR",
    "rs.": "INR",
    "inr": "INR",
    "$": "USD",
    "usd": "USD",
    "€": "EUR",
    "eur": "EUR",
    "£": "GBP",
    "gbp": "GBP",
}

BANK_HEADER_ALIASES: Dict[str, Tuple[str, ...]] = {
    "bank_name": ("bank name", "bank", "institution", "name of bank"),
    "account_number": ("account number", "account no", "acct no", "a/c no", "a/c", "account", "acct"),
    "account_type": ("account type", "a/c type", "type"),
    "opening_balance": ("opening balance", "opening bal", "op bal", "opening", "brought forward", "b/f"),
    "total_debits": ("closing debits", "closing debit", "total debits", "total debit", "debits", "debit", "withdrawals", "withdrawal", "dr"),
    "total_credits": ("closing credits", "closing credit", "total credits", "total credit", "credits", "credit", "deposits", "deposit", "cr"),
    "closing_balance": ("closing balance", "closing bal", "actual balance", "available balance", "net balance", "cl bal", "balance", "closing"),
    "currency": ("currency", "curr", "ccy"),
}


def parse_amount(raw: str) -> Tuple[Optional[float], Optional[str]]:
    """
    Parse a numeric amount string with Indian/Western commas, currency symbols,
    parentheses for negatives, or trailing Dr/Cr markers.
    """
    if raw is None:
        return None, None
    s = str(raw).strip()
    if not s or s in ("-", "--", "N/A", "NA", "nil", "Nil"):
        return None, None

    detected_curr = None
    curr_match = re.search(r"(₹|Rs\.?|INR|USD|EUR|GBP|\$|€|£)", s, re.IGNORECASE)
    if curr_match:
        detected_curr = CURRENCY_MAP.get(curr_match.group(1).lower())
        s = re.sub(r"(₹|Rs\.?|INR|USD|EUR|GBP|\$|€|£)", "", s, flags=re.IGNORECASE)

    is_negative = False
    if s.startswith("(") and s.endswith(")"):
        is_negative = True
        s = s[1:-1]

    s = re.sub(r"\b(cr|dr|credit|debit)\b\.?", "", s, flags=re.IGNORECASE).strip()
    s = s.replace(",", "").replace(" ", "")

    if not re.fullmatch(r"-?\d+(?:\.\d+)?", s):
        return None, detected_curr

    try:
        val = float(s)
        if is_negative:
            val = -abs(val)
        return val, detected_curr
    except ValueError:
        return None, detected_curr


def _match_column_map(header_row: List[str]) -> Dict[str, int]:
    col_map: Dict[str, int] = {}
    normalized = [re.sub(r"[^a-z0-9/ ]+", " ", c.lower()).strip() for c in header_row]
    for field, aliases in BANK_HEADER_ALIASES.items():
        for alias in aliases:
            for idx, col in enumerate(normalized):
                if idx in col_map.values():
                    continue
                if col == alias or alias in col.split() or (len(alias) > 3 and alias in col):
                    col_map[field] = idx
                    break
            if field in col_map:
                break
    return col_map


def _reconcile(bal: BankAccountBalance) -> None:
    if (
        bal.opening_balance is not None
        and bal.total_debits is not None
        and bal.total_credits is not None
    ):
        calc = round(bal.opening_balance + bal.total_credits - bal.total_debits, 2)
        bal.calculated_closing_balance = calc
        bal.is_reconciled = abs(round(bal.closing_balance, 2) - calc) < 0.01


def _detect_bank_name(text: str, fallback: str = "Unknown Bank") -> str:
    lower = text.lower()
    for kw in BANK_KEYWORDS:
        if kw in lower:
            if kw in ("sbi", "state bank"):
                return "SBI"
            if kw in ("bob", "bank of baroda"):
                return "Bank of Baroda"
            if kw in ("pnb", "punjab national"):
                return "PNB"
            if kw in ("hdfc", "icici", "idfc", "hsbc", "rbl", "dbs"):
                return kw.upper()
            return kw.title()
    return fallback


def _extract_from_tables(ctx: EmailContext) -> List[BankAccountBalance]:
    results: List[BankAccountBalance] = []
    for table in ctx.tables:
        header_idx: Optional[int] = None
        col_map: Dict[str, int] = {}

        for r_idx, row in enumerate(table[:15]):
            candidate_map = _match_column_map(row)
            has_balance_signal = "closing_balance" in candidate_map or (
                "total_debits" in candidate_map and "total_credits" in candidate_map
            )
            has_account_signal = "bank_name" in candidate_map or "account_number" in candidate_map
            if has_balance_signal and has_account_signal:
                header_idx = r_idx
                col_map = candidate_map
                break

        if header_idx is None:
            continue

        for row in table[header_idx + 1:]:
            if not any(cell.strip() for cell in row):
                continue

            bank_raw = row[col_map["bank_name"]].strip() if "bank_name" in col_map and col_map["bank_name"] < len(row) else ""
            acct_raw = row[col_map["account_number"]].strip() if "account_number" in col_map and col_map["account_number"] < len(row) else ""

            joined_label = f"{bank_raw} {acct_raw}".lower().strip()
            if not joined_label or joined_label.startswith(("total", "grand total", "sub total", "subtotal")):
                continue

            closing_val: Optional[float] = None
            curr = "INR"
            if "closing_balance" in col_map and col_map["closing_balance"] < len(row):
                closing_val, c = parse_amount(row[col_map["closing_balance"]])
                if c:
                    curr = c

            opening_val: Optional[float] = None
            if "opening_balance" in col_map and col_map["opening_balance"] < len(row):
                opening_val, c = parse_amount(row[col_map["opening_balance"]])
                if c and curr == "INR":
                    curr = c

            debits_val: Optional[float] = None
            if "total_debits" in col_map and col_map["total_debits"] < len(row):
                debits_val, _ = parse_amount(row[col_map["total_debits"]])

            credits_val: Optional[float] = None
            if "total_credits" in col_map and col_map["total_credits"] < len(row):
                credits_val, _ = parse_amount(row[col_map["total_credits"]])

            if closing_val is None:
                if opening_val is not None and debits_val is not None and credits_val is not None:
                    closing_val = round(opening_val + credits_val - debits_val, 2)
                else:
                    continue

            if "currency" in col_map and col_map["currency"] < len(row):
                c_txt = row[col_map["currency"]].strip().lower()
                if c_txt in CURRENCY_MAP:
                    curr = CURRENCY_MAP[c_txt]

            acct_type = row[col_map["account_type"]].strip() if "account_type" in col_map and col_map["account_type"] < len(row) else None
            bank_name = bank_raw or _detect_bank_name(f"{acct_raw} {ctx.subject}")
            bal = BankAccountBalance(
                bank_name=bank_name,
                account_number=acct_raw or "N/A",
                account_type=acct_type or None,
                opening_balance=opening_val,
                total_debits=debits_val,
                total_credits=credits_val,
                closing_balance=closing_val,
                currency=curr,
                as_of_date=ctx.parsed_date,
                source_message_id=ctx.message_id,
                source_file=", ".join(ctx.attachment_names) if ctx.attachment_names else None,
            )
            _reconcile(bal)
            results.append(bal)

    return results


def _extract_from_text(ctx: EmailContext) -> List[BankAccountBalance]:
    """
    Fallback parser for digital PDFs and plain-text bank balance emails.
    """
    text = ctx.text_content
    if not text:
        return []

    lower = f"{ctx.subject} {text}".lower()
    if not any(k in lower for k in ("closing balance", "bank balance", "opening balance", "account balance")):
        return []

    results: List[BankAccountBalance] = []

    # Try matching labelled single/multi-account blocks separated by blank lines or account headers
    def _find_metric(block: str, label_pattern: str) -> Tuple[Optional[float], Optional[str]]:
        m = re.search(
            rf"(?:{label_pattern})\s*[:\-]?\s*((?:₹|Rs\.?|INR|USD|EUR|GBP|\$|€|£)?\s*[\d,]+(?:\.\d{{1,2}})?)",
            block,
            re.IGNORECASE,
        )
        if m:
            return parse_amount(m.group(1))
        return None, None

    # Split into potential account blocks if multiple account numbers appear
    account_matches = list(re.finditer(r"(?:Account(?:\s*(?:No\.?|Number))?|A/c(?:\s*No\.?)?)\s*[:#\-]?\s*([A-Za-z0-9\*X\-]{4,24})", text, re.IGNORECASE))

    blocks: List[Tuple[str, str]] = []
    if len(account_matches) >= 2:
        for i, m in enumerate(account_matches):
            start = max(0, m.start() - 40)
            end = account_matches[i + 1].start() - 1 if i + 1 < len(account_matches) else len(text)
            blocks.append((m.group(1).strip(), text[start:end]))
    else:
        acct = account_matches[0].group(1).strip() if account_matches else "N/A"
        blocks.append((acct, text))

    for acct_no, block in blocks:
        closing_val, curr = _find_metric(block, r"closing\s*balance|actual\s*balance|available\s*balance|net\s*balance")
        opening_val, oc = _find_metric(block, r"opening\s*balance|brought\s*forward")
        debits_val, _ = _find_metric(block, r"closing\s*debits?|total\s*debits?|debits?")
        credits_val, _ = _find_metric(block, r"closing\s*credits?|total\s*credits?|credits?")

        if closing_val is None:
            continue

        bal = BankAccountBalance(
            bank_name=_detect_bank_name(f"{block} {ctx.subject}"),
            account_number=acct_no,
            opening_balance=opening_val,
            total_debits=debits_val,
            total_credits=credits_val,
            closing_balance=closing_val,
            currency=curr or oc or "INR",
            as_of_date=ctx.parsed_date,
            source_message_id=ctx.message_id,
            source_file=", ".join(ctx.attachment_names) if ctx.attachment_names else None,
        )
        _reconcile(bal)
        results.append(bal)

    return results


class BankBalanceExtractor:
    """Extracts bank account balances and debit/credit reconciliations from Excel, CSV, PDF, or text."""

    def can_handle(self, ctx: EmailContext) -> bool:
        haystack = f"{ctx.subject} {ctx.text_content}".lower()
        return any(
            kw in haystack
            for kw in ("bank balance", "closing balance", "opening balance", "closing debit", "closing credit", "account balance")
        )

    def parse(self, ctx: EmailContext) -> List[BankAccountBalance]:
        if ctx.tables:
            table_results = _extract_from_tables(ctx)
            if table_results:
                return table_results
        if self.can_handle(ctx):
            return _extract_from_text(ctx)
        return []


def summarize_bank_balances(balances: List[BankAccountBalance]) -> Dict[str, object]:
    """Aggregate total closing balance, debits, credits, and reconciliation health across accounts."""
    total_closing = round(sum(b.closing_balance for b in balances), 2)
    total_debits = round(sum(b.total_debits or 0.0 for b in balances), 2)
    total_credits = round(sum(b.total_credits or 0.0 for b in balances), 2)
    unreconciled = [b.account_number for b in balances if b.is_reconciled is False]
    return {
        "account_count": len(balances),
        "total_closing_balance": total_closing,
        "total_debits": total_debits,
        "total_credits": total_credits,
        "all_reconciled": len(unreconciled) == 0,
        "unreconciled_accounts": unreconciled,
    }


bank_balance_extractor = BankBalanceExtractor()
