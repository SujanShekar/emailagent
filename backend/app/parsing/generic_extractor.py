import re
from typing import Optional, Tuple
from bs4 import BeautifulSoup

from app.parsing.models import EmailContext, ParsedTransaction

FINANCIAL_KEYWORDS = [
    "receipt", "invoice", "payment", "paid", "debited", "credited",
    "charged", "order", "bill", "transaction", "amount", "total",
    "purchased", "subscription", "bank", "alert"
]

# Patterns that indicate an advertisement, promotional newsletter, coupon, or non-transaction
PROMOTIONAL_REJECT_PATTERNS = [
    r"\boffers?\b",
    r"\bdeals?\b",
    r"\bdiscounts?\b",
    r"\bsave\s+(?:more|up\s+to|big|rs|inr|\$|£|€|\d)",
    r"\bworth\s+[₹$€£\d]",
    r"\bpre-?order\s+(?:ends|offers?|now|open|your|is)\b",
    r"\bfree\s+(?:delivery|soundbar|shipping|trial|gift|q-series|pass)\b",
    r"\blimited\s+time\b",
    r"\bsuspended\b",
    r"\bfailed\b",
    r"\bcancellation\b",
    r"\bcoupon\b",
    r"\bnewsletter\b",
    r"\bpromo\b",
    r"\bvibe\s+coding\b",
    r"\bbring\s+your\s+files\b",
    r"\bturn\s+scattered\s+ideas\b",
    r"\bchanges\s+to\s+your\b",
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


def _clean_merchant(ctx: EmailContext) -> str:
    from_name = ctx.from_name.strip()
    from_addr = ctx.from_address.lower()
    subject = ctx.subject

    # Check known merchant domains first
    if "epicgames.com" in from_addr:
        return "Epic Games"
    if "swiggy" in from_addr:
        return "Swiggy"
    if "uber" in from_addr:
        return "Uber"
    if "spotify" in from_addr:
        return "Spotify"
    if "amazon" in from_addr:
        return "Amazon"
    if "cleartrip" in from_addr:
        return "Cleartrip"
    if "ixigo" in from_addr:
        return "ixigo"
    if "googleplay" in from_addr or ("google.com" in from_addr and "play" in from_addr):
        return "Google Play"
    if "obenev.com" in from_addr:
        return "Oben Electric"
    if "toingit.com" in from_addr:
        return "Toing"
    if "lenovo" in from_addr:
        return "Lenovo"
    if "razorpay" in from_addr:
        m = re.search(r"for\s+([A-Za-z0-9\s]+?)(?:\s+PRIVATE|\s+LTD|\s*$)", subject, re.IGNORECASE)
        if m:
            return m.group(1).strip().title()
        return "Razorpay"

    # If email was sent from personal/free email domains (forwarded or test emails)
    domain = from_addr.split("@")[-1] if "@" in from_addr else ""
    if domain in ("gmail.com", "outlook.com", "yahoo.com", "icloud.com", "proton.me", "live.com", "hotmail.com"):
        for known in ("Amazon", "Swiggy", "BESCOM", "Flipkart", "Zomato", "Uber", "Ola", "Myntra", "OpenAI", "Coin", "Zerodha", "Axis Bank", "ICICI Bank", "HDFC Bank", "SBI"):
            if known.lower() in subject.lower():
                return known
        return from_name or "Personal / Transfer"

    if from_name and from_name.lower() not in ("no-reply", "noreply", "support", "alerts", "info", "notifications", "billing", "service", "team"):
        return from_name

    parts = domain.split(".")
    name = parts[0]
    if name in ("mail", "notifications", "alerts", "orders", "info", "support") and len(parts) > 1:
        name = parts[1]
    return name.capitalize()


class GenericExtractor:
    """
    Fallback parser (Stage C / D) when no specific template matched.
    Strictly validates amounts with mandatory currency anchors, realistic limits (< 300,000),
    and filters out marketing/promotional newsletters.
    """
    def can_handle(self, ctx: EmailContext) -> bool:
        subject = ctx.subject.lower()
        full_text = f"{subject} {ctx.text_content}".lower()

        # Reject marketing / promo / non-transaction emails
        if any(re.search(pat, subject, re.IGNORECASE) for pat in PROMOTIONAL_REJECT_PATTERNS):
            return False

        return any(kw in full_text for kw in FINANCIAL_KEYWORDS)

    def parse(self, ctx: EmailContext) -> Optional[ParsedTransaction]:
        text = ctx.text_content
        subject = ctx.subject

        # 1. Check if email is eligible and not promotional
        if not self.can_handle(ctx):
            return None

        # 2. Extract Amount & Currency
        amount = None
        currency = "INR"
        confidence = 0.45

        # Prioritized regex search for anchored totals with mandatory currency symbols
        anchored_patterns = [
            # High-signal anchored patterns: "Total: ₹ 540.00" or "Debited for INR 1,200.00"
            r"(?:Total\s*(?:Amount|Paid)?|Grand\s*Total|Amount\s*(?:Paid|Debited|Credited)?|Paid|Debited\s*for|Charged)\s*[:\-]?\s*([₹$€£]|Rs\.?|INR|USD|EUR|GBP)\s*([\d,]+(?:\.\d{1,2})?)",
            # Standard Currency + Number: "₹ 450.00" or "Rs. 1,299.00"
            r"([₹$€£]|Rs\.?|INR|USD|EUR|GBP)\s*([\d,]+(?:\.\d{1,2})?)",
        ]

        for idx, pat in enumerate(anchored_patterns):
            for m in re.finditer(pat, text, re.IGNORECASE):
                curr_match = (m.group(1) or "").strip().lower()
                val_str = m.group(2).replace(",", "").strip()
                try:
                    parsed_val = float(val_str)
                    # Enforce realistic bounds (reject IDs or 0 amounts)
                    if 0 < parsed_val < 300000:
                        amount = parsed_val
                        if curr_match in CURRENCY_SYMBOLS:
                            currency = CURRENCY_SYMBOLS[curr_match]
                        elif "₹" in text or "inr" in text.lower():
                            currency = "INR"

                        confidence = 0.60 if idx == 0 else 0.50
                        break
                except ValueError:
                    continue
            if amount is not None:
                break

        # Fallback to HTML table search only with strict currency and realistic bounds
        if amount is None and ctx.soup:
            for cell in ctx.soup.find_all(["td", "th", "div", "span", "p"]):
                txt = cell.get_text(strip=True).lower()
                if "total" in txt or "amount" in txt:
                    parent = cell.find_parent(["tr", "div"])
                    if parent:
                        parent_txt = parent.get_text(separator=" ", strip=True)
                        m = re.search(r"([₹$€£]|Rs\.?|INR|USD|EUR|GBP)\s*([\d,]+(?:\.\d{1,2})?)", parent_txt, re.IGNORECASE)
                        if m:
                            try:
                                parsed_val = float(m.group(2).replace(",", "").strip())
                                if 0 < parsed_val < 300000:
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
        merchant_name = _clean_merchant(ctx)

        # 5. Extract Reference / Transaction ID
        ref_id = None
        ref_patterns = [
            r"\b(?:Reference(?:\s*(?:No\.?|ID|Number))?|Ref(?:\s*(?:No\.?|ID|Number))?|Transaction\s*(?:ID|#|No\.?)|UTR\s*(?:No\.?|Number)?|Order\s*(?:ID|#|Number)|Invoice\s*(?:ID|#|Number))\s*[:#\-]?\s*([A-Za-z0-9\-]{4,35})|\b(?:Invoice|Order)\s*[:#\-]\s*([A-Za-z0-9\-]{4,35})",
        ]
        stop_words_ref = {"attached", "here", "below", "receipt", "invoice", "details", "payment", "number", "account", "order"}
        for pat in ref_patterns:
            m = re.search(pat, text, re.IGNORECASE) or re.search(pat, subject, re.IGNORECASE)
            if m:
                candidate = (m.group(1) or (m.group(2) if m.lastindex and m.lastindex >= 2 else None) or "").strip()
                if candidate and candidate.lower() not in stop_words_ref:
                    ref_id = candidate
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
