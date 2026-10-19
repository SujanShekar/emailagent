import re
from typing import Optional

from app.parsing.models import EmailContext, ParsedTransaction
from app.parsing.registry import BaseTemplateParser


class UberParser(BaseTemplateParser):
    name = "uber"

    def can_handle(self, ctx: EmailContext) -> bool:
        addr = ctx.from_address.lower()
        sub = ctx.subject.lower()
        name = ctx.from_name.lower()
        return "uber.com" in addr or "uber" in name or "uber" in sub

    def parse(self, ctx: EmailContext) -> Optional[ParsedTransaction]:
        text = ctx.text_content
        html = ctx.html_content

        # 1. Extract Reference / Trip ID
        ref_id = None
        ref_patterns = [
            r"(?:Trip\s*(?:ID|number|#)|Invoice\s*(?:ID|number|#))\s*[:#\-]?\s*([A-Za-z0-9\-]{6,40})",
            r"(?:receipt\s*for)\s*([A-Za-z0-9\-]{8,40})",
        ]
        for pat in ref_patterns:
            m = re.search(pat, text, re.IGNORECASE) or re.search(pat, ctx.subject, re.IGNORECASE)
            if m:
                ref_id = m.group(1).strip()
                break

        # 2. Extract Amount & Currency
        amount = None
        currency = "INR"

        # Check for Uber total patterns (prioritize explicit Total over trip fare)
        patterns = [
            # Explicit Total / Total Paid / Amount Charged
            r"\b(?:Total|Total\s*Paid|Amount\s*Charged)\b\s*[:\-]?\s*([₹$£€]|Rs\.?|INR|USD|EUR|GBP)?\s*([\d,]+(?:\.\d{1,2})?)",
            # Subject line amount: [₹192.00] or $18.50
            r"(?:\[)\s*([₹$£€]|Rs\.?|INR|USD|EUR|GBP)\s*([\d,]+(?:\.\d{1,2})?)\s*(?:\])",
            # Trip fare / Fare as fallback
            r"(?:Trip\s*fare|Fare)\s*[:\-]?\s*([₹$£€]|Rs\.?|INR|USD|EUR|GBP)?\s*([\d,]+(?:\.\d{1,2})?)",
            # General currency match
            r"([₹$£€]|Rs\.?|INR|USD|EUR|GBP)\s*([\d,]+(?:\.\d{1,2})?)",
        ]

        for pat in patterns:
            for m in re.finditer(pat, text, re.IGNORECASE):
                curr_symbol = (m.group(1) or "").strip()
                val_str = m.group(2).replace(",", "").strip()
                try:
                    parsed_val = float(val_str)
                    if parsed_val > 0:
                        amount = parsed_val
                        if curr_symbol in ("$", "USD"):
                            currency = "USD"
                        elif curr_symbol in ("€", "EUR"):
                            currency = "EUR"
                        elif curr_symbol in ("£", "GBP"):
                            currency = "GBP"
                        elif curr_symbol in ("₹", "Rs", "Rs.", "INR"):
                            currency = "INR"
                        break
                except ValueError:
                    continue
            if amount is not None:
                break

        # If not found in text, search HTML
        if amount is None and ctx.soup:
            for cell in ctx.soup.find_all(["td", "div", "span", "p"]):
                txt = cell.get_text(strip=True).lower()
                if "total" in txt or "trip fare" in txt:
                    parent = cell.find_parent(["tr", "div"])
                    if parent:
                        parent_txt = parent.get_text(separator=" ", strip=True)
                        m = re.search(r"([₹$£€]|Rs\.?|INR|USD)?\s*([\d,]+(?:\.\d{1,2})?)", parent_txt)
                        if m:
                            try:
                                parsed_val = float(m.group(2).replace(",", "").strip())
                                if parsed_val > 0:
                                    amount = parsed_val
                                    curr = m.group(1)
                                    if curr in ("$", "USD"):
                                        currency = "USD"
                                    break
                            except ValueError:
                                pass

        if amount is None:
            return None

        # Payment method
        payment_method = None
        for method in ["Uber Cash", "UPI", "Paytm", "Credit Card", "Debit Card", "Google Pay", "Apple Pay", "Cash"]:
            if re.search(rf"\b{re.escape(method)}\b", text, re.IGNORECASE):
                payment_method = method
                break

        return ParsedTransaction(
            amount=amount,
            currency=currency,
            direction="debit",
            merchant_name="Uber",
            category="Transport",
            date=ctx.parsed_date or "",
            source_message_id=ctx.message_id,
            confidence=0.98,
            reference_id=ref_id,
            payment_method=payment_method,
            verified=1 if ctx.is_verified else 0,
            parser_name=self.name,
        )
