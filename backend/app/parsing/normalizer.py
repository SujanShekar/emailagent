from email import policy
from email.message import EmailMessage
from email.utils import parseaddr
import email
import io
import logging
import re
from typing import List, Optional, Tuple, Union
from bs4 import BeautifulSoup
from dateutil import parser as date_parser

from app.auth.keychain import get_pdf_passwords
from app.parsing.image_parser import IMAGE_EXTENSIONS, extract_image_text_in_memory
from app.parsing.models import EmailContext
from app.parsing.spreadsheet_parser import extract_spreadsheet_in_memory

logger = logging.getLogger(__name__)

# Security: Cap message bodies at 5MB to prevent memory exhaustion
MAX_BODY_SIZE = 5 * 1024 * 1024
# Security: Cap PDF attachments at 10MB to prevent memory exhaustion
MAX_PDF_SIZE = 10 * 1024 * 1024
# Security: Cap PDF page extraction at 15 pages to prevent decompression bombs / CPU spikes
MAX_PDF_PAGES = 15

SPREADSHEET_EXTENSIONS = (".xlsx", ".xlsm", ".xls", ".csv")


def parse_email_date(date_str: Optional[str]) -> Optional[str]:
    """Parse email Date header into ISO 8601 YYYY-MM-DD format."""
    if not date_str:
        return None
    try:
        dt = date_parser.parse(date_str)
        return dt.strftime("%Y-%m-%d")
    except Exception:
        return None


def _extract_space_tables_from_text(text: str) -> List[List[List[str]]]:
    """
    Fallback table reconstructor for unruled PDFs: splits lines on runs of 2+ spaces
    and groups consecutive multi-column lines into tables.
    """
    if not text:
        return []
    tables: List[List[List[str]]] = []
    current_table: List[List[str]] = []

    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            if len(current_table) >= 2:
                tables.append(current_table)
            current_table = []
            continue
        cols = [c.strip() for c in re.split(r"\s{2,}", line) if c.strip()]
        if len(cols) >= 2:
            current_table.append(cols)
        else:
            if len(current_table) >= 2:
                tables.append(current_table)
            current_table = []

    if len(current_table) >= 2:
        tables.append(current_table)
    return tables


def extract_pdf_details_in_memory(
    pdf_bytes: bytes,
    max_pages: int = MAX_PDF_PAGES,
    passwords: Optional[List[str]] = None,
) -> Tuple[str, str, List[List[List[str]]]]:
    """
    Extract text and tables from PDF raw bytes strictly in memory.
    Returns (text, status, tables) where status is one of:
      - 'ok': text or tables extracted
      - 'password_protected': encrypted PDF could not be unlocked
      - 'scanned': no selectable text layer (requires OCR) or oversized/invalid
    Never writes unencrypted files to disk and never logs passwords.
    """
    if not pdf_bytes or len(pdf_bytes) > MAX_PDF_SIZE:
        return "", "scanned", []

    used_password: Optional[str] = None
    extracted_pages: List[str] = []

    try:
        from pypdf import PdfReader

        with io.BytesIO(pdf_bytes) as stream:
            reader = PdfReader(stream)
            if reader.is_encrypted:
                candidates = [""] + (passwords if passwords is not None else get_pdf_passwords())
                decrypted = False
                for pwd in candidates:
                    try:
                        if reader.decrypt(pwd):
                            decrypted = True
                            used_password = pwd
                            break
                    except Exception:
                        continue
                if not decrypted:
                    logger.info("PDF attachment is password protected.")
                    return "", "password_protected", []

            page_count = min(len(reader.pages), max_pages)
            for idx in range(page_count):
                try:
                    txt = reader.pages[idx].extract_text()
                    if txt and txt.strip():
                        extracted_pages.append(txt.strip())
                except Exception as pe:
                    logger.debug(f"Error reading PDF page {idx}: {pe}")
    except Exception as e:
        logger.warning(f"Failed to extract in-memory PDF attachment: {e}")
        return "", "scanned", []

    pdf_text = "\n".join(extracted_pages).strip()
    extracted_tables: List[List[List[str]]] = []
    plumber_layout_pages: List[str] = []

    try:
        import pdfplumber

        with io.BytesIO(pdf_bytes) as stream:
            with pdfplumber.open(stream, password=used_password or "") as pdf:
                page_count = min(len(pdf.pages), max_pages)
                for idx in range(page_count):
                    page = pdf.pages[idx]
                    try:
                        for raw_table in page.extract_tables() or []:
                            cleaned_rows = [
                                [str(cell or "").strip() for cell in row]
                                for row in raw_table
                                if row and any(str(c or "").strip() for c in row)
                            ]
                            if cleaned_rows:
                                extracted_tables.append(cleaned_rows)
                    except Exception as te:
                        logger.debug(f"Error extracting PDF tables on page {idx}: {te}")
                    try:
                        layout_txt = page.extract_text(layout=True) or page.extract_text()
                        if layout_txt and layout_txt.strip():
                            plumber_layout_pages.append(layout_txt)
                    except Exception:
                        pass
    except Exception as e:
        logger.debug(f"pdfplumber extraction fallback skipped: {e}")

    plumber_text = "\n".join(plumber_layout_pages).strip()
    if not pdf_text and plumber_text:
        pdf_text = plumber_text

    if not extracted_tables:
        if pdf_text:
            extracted_tables = _extract_space_tables_from_text(pdf_text)
        if not extracted_tables and plumber_text:
            extracted_tables = _extract_space_tables_from_text(plumber_text)

    if pdf_text or extracted_tables:
        return pdf_text, "ok", extracted_tables
    return "", "scanned", []


def extract_pdf_text_in_memory(
    pdf_bytes: bytes,
    max_pages: int = MAX_PDF_PAGES,
    passwords: Optional[List[str]] = None,
) -> str:
    """
    Extract text from PDF raw bytes strictly in memory.
    Returns extracted text string, or empty string if encrypted/scanned/unparseable.
    """
    text, _, _ = extract_pdf_details_in_memory(pdf_bytes, max_pages=max_pages, passwords=passwords)
    return text


def _get_part_bytes(part) -> Optional[bytes]:
    """Safely extract raw attachment bytes strictly in memory."""
    try:
        payload = part.get_content()
        if isinstance(payload, bytes):
            return payload
        if isinstance(payload, str):
            return payload.encode("utf-8", errors="replace")
    except Exception:
        pass
    try:
        raw = part.get_payload(decode=True)
        if isinstance(raw, bytes):
            return raw
    except Exception:
        pass
    return None


def normalize_raw_email(raw_content: Union[bytes, str], message_id: str = "") -> EmailContext:
    """
    Parse an RFC 2822 email in memory into a normalized EmailContext.
    Includes in-memory extraction of:
      - Plain text & HTML bodies
      - Digital PDF attachments (pypdf)
      - Excel (.xlsx, .xlsm, .xls) & CSV spreadsheets (openpyxl / xlrd / csv)
      - Image attachments (Pillow + local offline Tesseract OCR when available)
    Does not persist raw bytes or bodies to disk.
    """
    if isinstance(raw_content, str):
        msg: EmailMessage = email.message_from_string(raw_content, policy=policy.default)
    else:
        msg: EmailMessage = email.message_from_bytes(raw_content, policy=policy.default)

    # 1. Extract Headers
    header_msg_id = msg.get("Message-ID", "")
    final_msg_id = message_id or header_msg_id or "unknown_id"

    raw_from = msg.get("From", "")
    from_name, from_address = parseaddr(raw_from)
    from_address = from_address.lower().strip()

    subject = str(msg.get("Subject", "")).strip()
    date_header = msg.get("Date", "")
    parsed_date = parse_email_date(date_header)

    # Authenticity check: parse Authentication-Results / Received-SPF
    auth_results = str(msg.get("Authentication-Results", "")).lower()
    received_spf = str(msg.get("Received-SPF", "")).lower()

    is_verified = True
    if "spf=fail" in auth_results or "dkim=fail" in auth_results or received_spf.startswith("fail"):
        is_verified = False

    # 2. Extract Body and Supported Attachments in Memory
    text_parts: List[str] = []
    html_parts: List[str] = []
    attachment_names: List[str] = []
    extracted_tables: List[List[List[str]]] = []
    has_pdf_attachment = False
    pdf_text_extracted = False
    has_spreadsheet_attachment = False
    spreadsheet_extracted = False
    has_image_attachment = False
    image_text_extracted = False
    requires_ocr = False
    has_password_protected_pdf = False

    def process_part(part):
        nonlocal has_pdf_attachment, pdf_text_extracted, has_spreadsheet_attachment, spreadsheet_extracted, has_image_attachment, image_text_extracted, requires_ocr, has_password_protected_pdf
        content_type = part.get_content_type().lower()
        content_disposition = str(part.get("Content-Disposition", "")).lower()
        filename = part.get_filename() or ""
        fname_lower = filename.lower()

        is_attachment = "attachment" in content_disposition or bool(filename)

        if is_attachment:
            if filename:
                attachment_names.append(filename)

            is_pdf = content_type == "application/pdf" or fname_lower.endswith(".pdf")
            is_spreadsheet = (
                fname_lower.endswith(SPREADSHEET_EXTENSIONS)
                or "spreadsheetml" in content_type
                or "ms-excel" in content_type
                or content_type == "text/csv"
            )
            is_image = content_type.startswith("image/") or fname_lower.endswith(IMAGE_EXTENSIONS)

            if is_pdf:
                has_pdf_attachment = True
                raw_payload = _get_part_bytes(part)
                if raw_payload:
                    pdf_text, pdf_status, pdf_tables = extract_pdf_details_in_memory(raw_payload)
                    if pdf_status == "ok":
                        pdf_text_extracted = True
                        if pdf_tables:
                            extracted_tables.extend(pdf_tables)
                        clean_fname = filename or "attachment.pdf"
                        text_parts.append(f"\n--- ATTACHED PDF ({clean_fname}) ---\n" + pdf_text[:MAX_BODY_SIZE])
                    elif pdf_status == "password_protected":
                        has_password_protected_pdf = True
                        text_parts.append(f"\n[Attached PDF: {filename or 'document.pdf'} - Password protected]")
                    else:
                        requires_ocr = True
                        text_parts.append(f"\n[Attached PDF: {filename or 'invoice.pdf'} - Scanned image / No text layer]")
                return

            if is_spreadsheet:
                has_spreadsheet_attachment = True
                raw_payload = _get_part_bytes(part)
                if raw_payload:
                    tables, sheet_text = extract_spreadsheet_in_memory(
                        raw_payload,
                        filename=filename,
                        content_type=content_type,
                    )
                    if tables:
                        spreadsheet_extracted = True
                        extracted_tables.extend(tables)
                        clean_fname = filename or "spreadsheet"
                        text_parts.append(f"\n--- ATTACHED SPREADSHEET ({clean_fname}) ---\n" + sheet_text[:MAX_BODY_SIZE])
                return

            if is_image:
                has_image_attachment = True
                raw_payload = _get_part_bytes(part)
                if raw_payload:
                    img_text, needs_ocr = extract_image_text_in_memory(raw_payload, filename=filename)
                    if img_text:
                        image_text_extracted = True
                        clean_fname = filename or "image"
                        text_parts.append(f"\n--- ATTACHED IMAGE ({clean_fname}) ---\n" + img_text[:MAX_BODY_SIZE])
                    elif needs_ocr:
                        requires_ocr = True
                        text_parts.append(f"\n[Attached Image: {filename or 'receipt.png'} - Requires local OCR]")
                return

            return

        # Normal text / html body parts
        try:
            payload = part.get_content()
            if isinstance(payload, str):
                if content_type == "text/plain":
                    text_parts.append(payload[:MAX_BODY_SIZE])
                elif content_type == "text/html":
                    html_parts.append(payload[:MAX_BODY_SIZE])
        except Exception:
            pass

    if msg.is_multipart():
        for part in msg.walk():
            process_part(part)
    else:
        process_part(msg)

    full_text = "\n".join(text_parts).strip()
    full_html = "\n".join(html_parts).strip()

    # If no plain text available, extract readable text from HTML
    if not full_text and full_html:
        try:
            soup = BeautifulSoup(full_html, "html.parser")
            for elem in soup(["script", "style", "noscript"]):
                elem.extract()
            full_text = soup.get_text(separator="\n", strip=True)
        except Exception:
            pass

    return EmailContext(
        message_id=final_msg_id,
        from_address=from_address,
        from_name=from_name,
        subject=subject,
        date_str=date_header,
        parsed_date=parsed_date,
        text_content=full_text,
        html_content=full_html,
        auth_results=auth_results,
        is_verified=is_verified,
        attachment_names=attachment_names,
        tables=extracted_tables,
        has_pdf_attachment=has_pdf_attachment,
        pdf_text_extracted=pdf_text_extracted,
        has_spreadsheet_attachment=has_spreadsheet_attachment,
        spreadsheet_extracted=spreadsheet_extracted,
        has_image_attachment=has_image_attachment,
        image_text_extracted=image_text_extracted,
        requires_ocr=requires_ocr,
        has_password_protected_pdf=has_password_protected_pdf,
    )
