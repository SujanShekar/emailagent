import email
from email import policy
import imaplib
import logging
from typing import Any, Dict, Generator, List, Optional, Tuple

logger = logging.getLogger(__name__)

# Standard IMAP configurations
PROVIDER_SERVERS = {
    "gmail": "imap.gmail.com",
    "outlook": "outlook.office365.com",
    "yahoo": "imap.mail.yahoo.com",
}

# Targeted financial query keywords for standard IMAP SEARCH
FINANCIAL_SEARCH_KEYWORDS = [
    "receipt",
    "invoice",
    "payment",
    "debited",
    "credited",
    "order",
    "subscription",
    "bill",
    "balance",
    "closing balance",
    "bank balance",
    "statement",
    "mutual fund",
    "valuation",
    "portfolio",
    "liquid",
    "closing",
]


class ImapClient:
    """
    Unified, read-only IMAP client supporting Gmail, Outlook, Yahoo, and custom servers.
    Enforces MBOX.select(readonly=True) so emails are never altered or deleted.
    """
    def __init__(
        self,
        provider: str = "gmail",
        username: Optional[str] = None,
        password: Optional[str] = None,
        server: Optional[str] = None,
        port: int = 993,
    ):
        self.provider = (provider or "gmail").lower()
        self.username = username
        self.password = password
        self.server = server or PROVIDER_SERVERS.get(self.provider, "imap.gmail.com")
        self.port = port

    def _connect(self) -> imaplib.IMAP4_SSL:
        """Establish a secure TLS connection and log in with read-only intent."""
        if not self.username or not self.password:
            raise ValueError(f"IMAP credentials missing for {self.provider}.")

        try:
            client = imaplib.IMAP4_SSL(self.server, self.port)
            client.login(self.username, self.password)
            # CRUCIAL: Select mailbox in strict READ-ONLY mode
            # For Gmail, "[Gmail]/All Mail" covers both inbox and archived receipts.
            target_folder = '"[Gmail]/All Mail"' if self.provider == "gmail" else "INBOX"
            status, _ = client.select(target_folder, readonly=True)
            if status != "OK":
                status, _ = client.select("INBOX", readonly=True)
                if status != "OK":
                    raise RuntimeError("Failed to select mailbox in read-only mode.")
            return client
        except Exception as e:
            logger.error(f"IMAP connection failed ({self.provider} - {self.server}): {e}")
            raise

    def test_connection(self) -> Tuple[bool, str]:
        """Test authentication and read-only mailbox access."""
        try:
            client = self._connect()
            client.logout()
            return True, f"Successfully connected to {self.provider.capitalize()} ({self.server})."
        except Exception as e:
            return False, str(e)

    def search_candidate_message_ids(self, limit: int = 250) -> List[str]:
        """
        Search mailbox for messages matching financial keywords in SUBJECT using permanent UIDs.
        Returns a list of immutable string message UIDs.
        """
        client = self._connect()
        discovered_uids = set()

        try:
            # Run targeted search queries across financial terms using permanent UIDs
            for kw in FINANCIAL_SEARCH_KEYWORDS:
                try:
                    status, data = client.uid("SEARCH", None, f'(SUBJECT "{kw}")')
                    if status == "OK" and data and data[0]:
                        uids = data[0].split()
                        discovered_uids.update(uids)
                except Exception as e:
                    logger.warning(f"IMAP UID search error for keyword '{kw}': {e}")

            # Return list of message UIDs (most recent first, up to limit)
            sorted_uids = sorted(list(discovered_uids), key=lambda x: int(x) if x.isdigit() else 0, reverse=True)
            return [m_id.decode("utf-8") if isinstance(m_id, bytes) else str(m_id) for m_id in sorted_uids[:limit]]
        finally:
            try:
                client.logout()
            except Exception:
                pass

    def fetch_raw_message(self, message_id: str) -> Optional[bytes]:
        """
        Fetch RFC 2822 raw message bytes for a given message UID strictly in memory.
        """
        batch = self.fetch_messages_batch([str(message_id)])
        return batch.get(str(message_id))

    def fetch_messages_batch(self, message_ids: List[str]) -> Dict[str, bytes]:
        """
        Fetch RFC 2822 raw message bytes for multiple message UIDs over a single TLS connection.
        """
        if not message_ids:
            return {}

        client = self._connect()
        results: Dict[str, bytes] = {}
        try:
            for m_id in message_ids:
                try:
                    status, data = client.uid("FETCH", str(m_id), "(RFC822)")
                    if status == "OK" and data:
                        for response_part in data:
                            if isinstance(response_part, tuple) and len(response_part) > 1:
                                results[str(m_id)] = response_part[1]
                                break
                except Exception as e:
                    logger.warning(f"Error fetching IMAP message UID {m_id}: {e}")
            return results
        finally:
            try:
                client.logout()
            except Exception:
                pass
