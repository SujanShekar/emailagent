from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional
from bs4 import BeautifulSoup


@dataclass
class EmailContext:
    """In-memory representation of an email being processed. Discarded immediately after parsing."""
    message_id: str
    from_address: str
    from_name: str
    subject: str
    date_str: str
    parsed_date: Optional[str]  # ISO format YYYY-MM-DD
    text_content: str
    html_content: str
    auth_results: str = ""
    is_verified: bool = True
    attachment_names: List[str] = field(default_factory=list)
    tables: List[List[List[str]]] = field(default_factory=list)
    has_pdf_attachment: bool = False
    pdf_text_extracted: bool = False
    has_spreadsheet_attachment: bool = False
    spreadsheet_extracted: bool = False
    has_image_attachment: bool = False
    image_text_extracted: bool = False
    requires_ocr: bool = False
    has_password_protected_pdf: bool = False
    _soup: Optional[BeautifulSoup] = None

    @property
    def soup(self) -> Optional[BeautifulSoup]:
        if self._soup is None and self.html_content:
            try:
                self._soup = BeautifulSoup(self.html_content, "html.parser")
            except Exception:
                self._soup = None
        return self._soup


@dataclass
class ParsedTransaction:
    """Structured financial transaction extracted from an email."""
    amount: float
    currency: str
    direction: str  # 'debit' or 'credit'
    merchant_name: str
    date: str  # ISO YYYY-MM-DD
    source_message_id: str
    confidence: float  # 0.0 - 1.0 (1.0 = exact template, 0.5 = generic fallback)
    category: Optional[str] = None
    reference_id: Optional[str] = None
    payment_method: Optional[str] = None
    sender_email: Optional[str] = None
    subject: Optional[str] = None
    verified: int = 1  # 1 = verified, 0 = unverified (SPF/DKIM fail)
    parser_name: str = "generic"


@dataclass
class BankAccountBalance:
    """Structured bank account balance snapshot extracted from email/PDF/Excel."""
    bank_name: str
    account_number: str
    closing_balance: float
    currency: str = "INR"
    account_type: Optional[str] = None
    opening_balance: Optional[float] = None
    total_debits: Optional[float] = None
    total_credits: Optional[float] = None
    calculated_closing_balance: Optional[float] = None
    is_reconciled: Optional[bool] = None
    as_of_date: Optional[str] = None
    source_message_id: str = ""
    source_file: Optional[str] = None


@dataclass
class MutualFundHolding:
    """Structured mutual fund holding / valuation snapshot extracted from email/PDF/Excel."""
    fund_name: str
    current_value: float
    category: str = "Other"  # Liquid, Debt, Equity, Hybrid, Other
    currency: str = "INR"
    amc_name: Optional[str] = None
    folio_number: Optional[str] = None
    units: Optional[float] = None
    nav: Optional[float] = None
    invested_value: Optional[float] = None
    as_of_date: Optional[str] = None
    source_message_id: str = ""
    source_file: Optional[str] = None
