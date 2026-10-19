import re
from typing import Optional, Tuple
from bs4 import BeautifulSoup

from app.parsing.models import EmailContext, ParsedTransaction

FINANCIAL_KEYWORDS = [
    "receipt", "invoice", "payment", "paid", "debited", "credited",
    "charged", "order", "bill", "transaction", "amount", "total",
    "purchased", "subscription", "bank", "alert"
]

CURRENCY_SYMBOLS = {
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


def _clean_merchant_from_domain(email_addr: str) -> str:
    """Derive clean merchant name from email domain (e.g. alerts@hdfcbank.net -> Hdfcbank)."""
    if "@" not in email_addr:
        return "Unknown Merchant"
    domain = email_addr.split("@")[-1].lower()
    # Strip common TLDs and subdomains
    parts = domain.split(".")
    name = parts[0]
    if name in ("mail", "notifications", "alerts", "orders", "info", "support") and len(parts) > 1:
        name = parts[1]
    return name.capitalize()


class GenericExtractor:
    """
    Fallback parser (Stage C / D) when no specific template matched.
    Uses anchored regex to find amounts, currencies, dates, and reference numbers.
    Assigns low confidence (0.45 - 0.55).
    """
    def can_handle(self, ctx: EmailContext) -> bool:
        full_text = f"{ctx.subject} {ctx.text_content}".lower()
        return any(kw in full_text for kw in FINANCIAL_KEYWORDS)

    def parse(self, ctx: EmailContext) -> Optional[ParsedTransaction]:
        text = ctx.text_content
        subject = ctx.subject

        # 1. Check if email mentions payments or receipts
        if not self.can_handle(ctx):
            return None

        # 2. Extract Amount & Currency
        amount = None
        currency = "USD"
        confidence = 0.45

        # Prioritized regex search for anchored totals
        anchored_patterns = [
            # High-signal anchored patterns: "Total: ₹ 540.00" or "Debited for INR 1,200.00"
            r"(?:Total\s*(?:Amount|Paid)?|Grand\s*Total|Amount\s*(?:Paid|Debited|Credited)?|Paid|Debited\s*for|Charged)\s*[:\-]?\s*([₹$€£]|Rs\.?|INR|USD|EUR|GBP)?\s*([\d,]+(?:\.\d{1,2})?)",
            # Standard Currency + Number: "₹ 450.00"
            r"([₹$€£]|Rs\.?|INR|USD|EUR|GBP)\s*([\d,]+(?:\.\d{1,2})?)",
        ]

        for idx, pat in enumerate(anchored_patterns):
            for m in re.finditer(pat, text, re.IGNORECASE):
                curr_match = (m.group(1) or "").strip().lower()
                val_str = m.group(2).replace(",", "").strip()
                try:
                    parsed_val = float(val_str)
                    if parsed_val > 0 and parsed_val < 1000000:  # reasonable upper bound
                        amount = parsed_val
                        if curr_match in CURRENCY_SYMBOLS:
                            currency = CURRENCY_SYMBOLS[curr_match]
                        elif "₹" in text or "inr" in text.lower():
                            currency = "INR"

                        # Boost confidence slightly if matched anchored label
                        confidence = 0.55 if idx == 0 else 0.45
                        break
                except ValueError:
                    continue
            if amount is not None:
                break

        # Fallback to HTML if text search didn't find amount
        if amount is None and ctx.soup:
            for cell in ctx.soup.find_all(["td", "th", "div", "span", "p"]):
                txt = cell.get_text(strip=True).lower()
                if "total" in txt or "amount" in txt:
                    parent = cell.find_parent(["tr", "div"])
                    if parent:
                        parent_txt = parent.get_text(separator=" ", strip=True)
                        m = re.search(r"([₹$€£]|Rs\.?|INR|USD|EUR|GBP)?\s*([\d,]+(?:\.\d{1,2})?)", parent_txt)
                        if m:
                            try:
                                parsed_val = float(m.group(2).replace(",", "").strip())
                                if parsed_val > 0:
                                    amount = parsed_val
                                    curr = (m.group(1) or "").strip().lower()
                                    if curr in CURRENCY_SYMBOLS:
                                        currency = CURRENCY_SYMBOLS[curr]
                                    confidence = 0.50
                                    break
                            except ValueError:
                                pass

        if amount is None:
            return None

        # 3. Determine Direction (debit vs credit)
        full_lower = f"{subject} {text}".lower()
        direction = "debit"
        if "credited to" in full_lower or "refund" in full_lower or "cashback" in full_lower or "received from" in full_lower:
            direction = "credit"

        # 4. Extract Merchant Name
        merchant_name = ctx.from_name.strip()
        # Clean generic sender names
        if not merchant_name or merchant_name.lower() in ("no-reply", "noreply", "support", "alerts", "info", "notifications", "billing", "service"):
            merchant_name = _clean_merchant_from_domain(ctx.from_address)

        # 5. Extract Reference / Transaction ID
        ref_id = None
        ref_patterns = [
            r"(?:Ref\s*(?:No\.?|ID)?|Transaction\s*(?:ID|#|No\.?)|UTR\s*(?:No\.?|Number)?|Order\s*(?:ID|#|Number)|Invoice\s*(?:ID|#|Number))\s*[:#\-]?\s*([A-Za-z0-9\-]{6,35})",
        ]
        for pat in ref_patterns:
            m = re.search(pat, text, re.IGNORECASE) or re.search(pat, subject, re.IGNORECASE)
            if m:
                ref_id = m.group(1).strip()
                break

        return ParsedTransaction(
            amount=amount,
            currency=currency,
            direction=direction,
            merchant_name=merchant_name,
            category="General",
            date=ctx.parsed_date or "",
            source_message_id=ctx.message_id,
            confidence=confidence,
            reference_id=ref_id,
            verified=1 if ctx.is_verified else 0,
            parser_name="generic",
        )


generic_extractor = GenericExtractor()
