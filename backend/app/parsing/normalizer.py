from email import policy
from email.message import EmailMessage
from email.utils import parseaddr
import email
import io
import logging
from typing import Optional, Union
from bs4 import BeautifulSoup
from dateutil import parser as date_parser

from app.parsing.models import EmailContext

logger = logging.getLogger(__name__)

# Security: Cap message bodies at 5MB to prevent memory exhaustion
MAX_BODY_SIZE = 5 * 1024 * 1024
# Security: Cap PDF attachments at 10MB to prevent memory exhaustion
MAX_PDF_SIZE = 10 * 1024 * 1024
# Security: Cap PDF page extraction at 15 pages to prevent decompression bombs / CPU spikes
MAX_PDF_PAGES = 15


def parse_email_date(date_str: Optional[str]) -> Optional[str]:
    """Parse email Date header into ISO 8601 YYYY-MM-DD format."""
    if not date_str:
        return None
    try:
        dt = date_parser.parse(date_str)
        return dt.strftime("%Y-%m-%d")
    except Exception:
        return None


def extract_pdf_text_in_memory(pdf_bytes: bytes, max_pages: int = MAX_PDF_PAGES) -> str:
    """
    Extract text from PDF raw bytes strictly in memory using pypdf.
    Returns extracted text string, or empty string if encrypted/scanned/unparseable.
    Never writes unencrypted files to disk.
    """
    if not pdf_bytes or len(pdf_bytes) > MAX_PDF_SIZE:
        return ""
    try:
        from pypdf import PdfReader
        with io.BytesIO(pdf_bytes) as stream:
            reader = PdfReader(stream)
            if reader.is_encrypted:
                try:
                    # Attempt decrypt with empty password (common for readable receipts)
                    reader.decrypt("")
                except Exception:
                    logger.info("PDF attachment is password protected.")
                    return ""
            extracted_pages = []
            page_count = min(len(reader.pages), max_pages)
            for idx in range(page_count):
                try:
                    p = reader.pages[idx]
                    txt = p.extract_text()
                    if txt and txt.strip():
                        extracted_pages.append(txt.strip())
                except Exception as pe:
                    logger.debug(f"Error reading PDF page {idx}: {pe}")
            return "\n".join(extracted_pages).strip()
    except Exception as e:
        logger.warning(f"Failed to extract in-memory PDF attachment: {e}")
        return ""


def normalize_raw_email(raw_content: Union[bytes, str], message_id: str = "") -> EmailContext:
    """
    Parse an RFC 2822 email in memory into a normalized EmailContext.
    Includes in-memory extraction of digital PDF attachments.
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

    # 2. Extract Body and PDF Attachments in Memory
    text_parts = []
    html_parts = []
    attachment_names = []
    has_pdf_attachment = False
    pdf_text_extracted = False
    requires_ocr = False

    def process_part(part):
        nonlocal has_pdf_attachment, pdf_text_extracted, requires_ocr
        content_type = part.get_content_type().lower()
        content_disposition = str(part.get("Content-Disposition", "")).lower()
        filename = part.get_filename() or ""
        
        is_attachment = "attachment" in content_disposition or bool(filename)

        if is_attachment:
            if filename:
                attachment_names.append(filename)

            is_pdf = content_type == "application/pdf" or filename.lower().endswith(".pdf")
            if is_pdf:
                has_pdf_attachment = True
                raw_payload = None
                try:
                    payload = part.get_content()
                    if isinstance(payload, bytes):
                        raw_payload = payload
                except Exception:
                    pass
                if raw_payload is None:
                    try:
                        raw_payload = part.get_payload(decode=True)
                    except Exception:
                        pass

                if raw_payload:
                    pdf_text = extract_pdf_text_in_memory(raw_payload)
                    if pdf_text.strip():
                        pdf_text_extracted = True
                        clean_fname = filename or "attachment.pdf"
                        text_parts.append(f"\n--- ATTACHED PDF ({clean_fname}) ---\n" + pdf_text[:MAX_BODY_SIZE])
                    else:
                        # Attachment exists but has no selectable text stream (scanned image)
                        requires_ocr = True
                        text_parts.append(f"\n[Attached PDF: {filename or 'invoice.pdf'} - Scanned image / No text layer]")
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
            # Remove scripts and styles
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
        has_pdf_attachment=has_pdf_attachment,
        pdf_text_extracted=pdf_text_extracted,
        requires_ocr=requires_ocr,
    )
