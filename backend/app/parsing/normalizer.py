from email import policy
from email.message import EmailMessage
from email.utils import parseaddr
import email
import logging
from typing import Optional, Union
from bs4 import BeautifulSoup
from dateutil import parser as date_parser

from app.parsing.models import EmailContext

logger = logging.getLogger(__name__)

# Security: Cap message bodies at 5MB to prevent memory exhaustion
MAX_BODY_SIZE = 5 * 1024 * 1024


def parse_email_date(date_str: Optional[str]) -> Optional[str]:
    """Parse email Date header into ISO 8601 YYYY-MM-DD format."""
    if not date_str:
        return None
    try:
        dt = date_parser.parse(date_str)
        return dt.strftime("%Y-%m-%d")
    except Exception:
        return None


def normalize_raw_email(raw_content: Union[bytes, str], message_id: str = "") -> EmailContext:
    """
    Parse an RFC 2822 email in memory into a normalized EmailContext.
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

    # 2. Extract Body in Memory
    text_parts = []
    html_parts = []

    if msg.is_multipart():
        for part in msg.walk():
            # Skip non-text attachments
            content_type = part.get_content_type()
            content_disposition = str(part.get("Content-Disposition", ""))
            if "attachment" in content_disposition:
                continue

            try:
                payload = part.get_content()
                if isinstance(payload, str):
                    if content_type == "text/plain":
                        text_parts.append(payload[:MAX_BODY_SIZE])
                    elif content_type == "text/html":
                        html_parts.append(payload[:MAX_BODY_SIZE])
            except Exception:
                pass
    else:
        content_type = msg.get_content_type()
        try:
            payload = msg.get_content()
            if isinstance(payload, str):
                if content_type == "text/plain":
                    text_parts.append(payload[:MAX_BODY_SIZE])
                elif content_type == "text/html":
                    html_parts.append(payload[:MAX_BODY_SIZE])
        except Exception:
            pass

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
    )
