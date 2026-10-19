import re
from typing import Optional
from bs4 import BeautifulSoup

from app.parsing.models import EmailContext, ParsedTransaction
from app.parsing.registry import BaseTemplateParser


class SwiggyParser(BaseTemplateParser):
    name = "swiggy"

    def can_handle(self, ctx: EmailContext) -> bool:
        addr = ctx.from_address.lower()
        sub = ctx.subject.lower()
        name = ctx.from_name.lower()
        return "swiggy" in addr or "swiggy" in name or "swiggy" in sub

    def parse(self, ctx: EmailContext) -> Optional[ParsedTransaction]:
        text = ctx.text_content
        html = ctx.html_content

        # 1. Extract Reference / Order ID
        ref_id = None
        # Example: Order #123456789 or Order ID: 123456789 or Swiggy Order 123456789
        ref_patterns = [
            r"Order\s*(?:#|ID|No\.?|Number)?\s*[:#\-]?\s*(\d{8,16})",
            r"order\s*id\s*[:\-]?\s*(\d{8,16})",
            r"swiggy\s*order\s*#?\s*(\d{8,16})",
        ]
        for pat in ref_patterns:
            m = re.search(pat, ctx.subject, re.IGNORECASE) or re.search(pat, text, re.IGNORECASE)
            if m:
                ref_id = m.group(1).strip()
                break

        # 2. Extract Amount
        amount = None
        currency = "INR"

        # Regex over text with anchored order totals
        total_patterns = [
            # Total / Grand Total / Bill Total / Paid Amount
            r"(?:Grand\s*Total|Bill\s*Total|Total\s*(?:Amount|Paid)?|Order\s*Total|Paid\s*Amount|Amount\s*Paid)\s*[:\-]?\s*(?:₹|Rs\.?|INR)?\s*([\d,]+(?:\.\d{1,2})?)",
            # Paid using UPI / Card / etc.
            r"(?:Paid\s*via|Paid\s*using|Payment\s*by)[^\n\r\d]*[₹Rs\.INR\s]*([\d,]+(?:\.\d{1,2})?)",
            # Isolated currency + number
            r"(?:₹|Rs\.?|INR)\s*([\d,]+(?:\.\d{1,2})?)",
        ]

        for pat in total_patterns:
            matches = re.findall(pat, text, re.IGNORECASE)
            if matches:
                # Find the maximum or most likely total
                for val_str in matches:
                    clean_str = val_str.replace(",", "").strip()
                    try:
                        parsed_val = float(clean_str)
                        if parsed_val > 0:
                            amount = parsed_val
                            break
                    except ValueError:
                        continue
            if amount is not None:
                break

        # If not found in plain text, inspect HTML table elements
        if amount is None and ctx.soup:
            for cell in ctx.soup.find_all(["td", "th", "div", "span", "p"]):
                txt = cell.get_text(strip=True).lower()
                if "total" in txt or "grand total" in txt:
                    # Look at next sibling or parent
                    parent = cell.find_parent(["tr", "div"])
                    if parent:
                        parent_txt = parent.get_text(separator=" ", strip=True)
                        m = re.search(r"[₹Rs\.INR\s]*([\d,]+(?:\.\d{1,2})?)", parent_txt, re.IGNORECASE)
                        if m:
                            try:
                                parsed_val = float(m.group(1).replace(",", "").strip())
                                if parsed_val > 0:
                                    amount = parsed_val
                                    break
                            except ValueError:
                                pass

        if amount is None:
            return None

        # Detect payment method if mentioned
        payment_method = None
        for method in ["UPI", "Credit Card", "Debit Card", "Netbanking", "Paytm", "Google Pay", "PhonePe", "Amazon Pay", "Swiggy Money", "Cash on Delivery"]:
            if re.search(rf"\b{re.escape(method)}\b", text, re.IGNORECASE):
                payment_method = method
                break

        return ParsedTransaction(
            amount=amount,
            currency=currency,
            direction="debit",
            merchant_name="Swiggy",
            category="Food & Dining",
            date=ctx.parsed_date or "",
            source_message_id=ctx.message_id,
            confidence=0.98,
            reference_id=ref_id,
            payment_method=payment_method,
            verified=1 if ctx.is_verified else 0,
            parser_name=self.name,
        )
