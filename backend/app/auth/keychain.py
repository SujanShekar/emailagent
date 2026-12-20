import glob
import json
import logging
from pathlib import Path
from typing import List, Optional, Tuple
import keyring
from app.config import settings

logger = logging.getLogger(__name__)

REFRESH_TOKEN_KEY = "refresh_token"
CLIENT_ID_KEY = "google_client_id"
CLIENT_SECRET_KEY = "google_client_secret"
USER_EMAIL_KEY = "user_email"
IMAP_PROVIDER_KEY = "imap_provider"
IMAP_USER_KEY = "imap_user"
IMAP_PASSWORD_KEY = "imap_password"
IMAP_SERVER_KEY = "imap_server"
IMAP_PORT_KEY = "imap_port"
PDF_PASSWORDS_KEY = "pdf_passwords"


def save_refresh_token(refresh_token: str) -> None:
    """Store the OAuth refresh token securely in the OS keychain."""
    keyring.set_password(settings.KEYRING_SERVICE_NAME, REFRESH_TOKEN_KEY, refresh_token)
    logger.info("Securely stored refresh token in OS keychain.")


def get_refresh_token() -> Optional[str]:
    """Retrieve the OAuth refresh token from the OS keychain."""
    try:
        return keyring.get_password(settings.KEYRING_SERVICE_NAME, REFRESH_TOKEN_KEY)
    except Exception as e:
        logger.error(f"Failed to read refresh token from keychain: {e}")
        return None


def delete_refresh_token() -> None:
    """Delete the refresh token from the OS keychain."""
    try:
        keyring.delete_password(settings.KEYRING_SERVICE_NAME, REFRESH_TOKEN_KEY)
        logger.info("Deleted refresh token from OS keychain.")
    except Exception:
        pass


def save_user_email(email: str) -> None:
    """Save the authenticated user's email address."""
    keyring.set_password(settings.KEYRING_SERVICE_NAME, USER_EMAIL_KEY, email)


def get_user_email() -> Optional[str]:
    """Retrieve the authenticated user's email address."""
    try:
        return keyring.get_password(settings.KEYRING_SERVICE_NAME, USER_EMAIL_KEY)
    except Exception:
        return None


def delete_user_email() -> None:
    """Delete the authenticated user's email address."""
    try:
        keyring.delete_password(settings.KEYRING_SERVICE_NAME, USER_EMAIL_KEY)
    except Exception:
        pass


def save_client_credentials(client_id: str, client_secret: str) -> None:
    """Save Google OAuth client credentials to OS keychain."""
    keyring.set_password(settings.KEYRING_SERVICE_NAME, CLIENT_ID_KEY, client_id)
    keyring.set_password(settings.KEYRING_SERVICE_NAME, CLIENT_SECRET_KEY, client_secret)
    logger.info("Saved Google client credentials to OS keychain.")


def delete_client_credentials() -> None:
    """Delete Google OAuth client credentials from OS keychain."""
    try:
        keyring.delete_password(settings.KEYRING_SERVICE_NAME, CLIENT_ID_KEY)
    except Exception:
        pass
    try:
        keyring.delete_password(settings.KEYRING_SERVICE_NAME, CLIENT_SECRET_KEY)
    except Exception:
        pass


def save_imap_credentials(provider: str, email: str, password: str, server: Optional[str] = None, port: int = 993) -> None:
    """Save IMAP credentials securely in the OS keychain."""
    keyring.set_password(settings.KEYRING_SERVICE_NAME, IMAP_PROVIDER_KEY, provider)
    keyring.set_password(settings.KEYRING_SERVICE_NAME, IMAP_USER_KEY, email)
    keyring.set_password(settings.KEYRING_SERVICE_NAME, IMAP_PASSWORD_KEY, password)
    if server:
        keyring.set_password(settings.KEYRING_SERVICE_NAME, IMAP_SERVER_KEY, server)
    keyring.set_password(settings.KEYRING_SERVICE_NAME, IMAP_PORT_KEY, str(port))
    save_user_email(email)
    logger.info(f"Securely stored {provider} IMAP credentials in OS keychain.")


def get_imap_credentials() -> Tuple[Optional[str], Optional[str], Optional[str], Optional[str], int, Optional[str]]:
    """
    Resolve IMAP credentials from:
    1. Settings / Environment variables (.env)
    2. OS Keychain
    Returns: (provider, email, password, server, port, source)
    """
    # 1. Check settings / .env
    if settings.IMAP_USER and settings.IMAP_PASSWORD:
        return (
            settings.IMAP_PROVIDER or "gmail",
            settings.IMAP_USER,
            settings.IMAP_PASSWORD,
            settings.IMAP_SERVER,
            settings.IMAP_PORT,
            "env",
        )

    # 2. Check OS Keychain
    try:
        user = keyring.get_password(settings.KEYRING_SERVICE_NAME, IMAP_USER_KEY)
        pwd = keyring.get_password(settings.KEYRING_SERVICE_NAME, IMAP_PASSWORD_KEY)
        prov = keyring.get_password(settings.KEYRING_SERVICE_NAME, IMAP_PROVIDER_KEY) or "gmail"
        srv = keyring.get_password(settings.KEYRING_SERVICE_NAME, IMAP_SERVER_KEY)
        port_str = keyring.get_password(settings.KEYRING_SERVICE_NAME, IMAP_PORT_KEY) or "993"
        port = int(port_str) if port_str.isdigit() else 993
        if user and pwd:
            return prov, user, pwd, srv, port, "keychain"
    except Exception as e:
        logger.warning(f"Error reading IMAP credentials from keychain: {e}")

    return None, None, None, None, 993, None


def get_pdf_passwords() -> List[str]:
    """Retrieve the list of stored PDF decryption passwords from the OS keychain."""
    try:
        raw = keyring.get_password(settings.KEYRING_SERVICE_NAME, PDF_PASSWORDS_KEY)
        if not raw:
            return []
        data = json.loads(raw)
        if isinstance(data, list):
            return [str(p) for p in data if isinstance(p, str) and p]
    except Exception as e:
        logger.warning(f"Failed to read PDF passwords from keychain: {e}")
    return []


def add_pdf_password(password: str) -> int:
    """Add a PDF password to the OS keychain list (deduplicated). Never logs the password."""
    pwd = password.strip()
    if not pwd:
        return len(get_pdf_passwords())
    passwords = get_pdf_passwords()
    if pwd not in passwords:
        passwords.append(pwd)
        keyring.set_password(settings.KEYRING_SERVICE_NAME, PDF_PASSWORDS_KEY, json.dumps(passwords))
        logger.info("Stored PDF password in OS keychain.")
    return len(passwords)


def delete_pdf_password(password: Optional[str] = None) -> int:
    """Remove a specific PDF password or clear all stored PDF passwords from the OS keychain."""
    if password is None:
        delete_pdf_passwords()
        return 0
    passwords = [p for p in get_pdf_passwords() if p != password]
    if not passwords:
        delete_pdf_passwords()
        return 0
    keyring.set_password(settings.KEYRING_SERVICE_NAME, PDF_PASSWORDS_KEY, json.dumps(passwords))
    return len(passwords)


def delete_pdf_passwords() -> None:
    """Delete all stored PDF passwords from the OS keychain."""
    try:
        keyring.delete_password(settings.KEYRING_SERVICE_NAME, PDF_PASSWORDS_KEY)
        logger.info("Deleted PDF passwords from OS keychain.")
    except Exception:
        pass


def delete_imap_credentials() -> None:
    """Delete IMAP credentials from the OS keychain."""
    for key in (IMAP_PROVIDER_KEY, IMAP_USER_KEY, IMAP_PASSWORD_KEY, IMAP_SERVER_KEY, IMAP_PORT_KEY):
        try:
            keyring.delete_password(settings.KEYRING_SERVICE_NAME, key)
        except Exception:
            pass


def _find_credentials_file() -> Optional[Path]:
    """Look for credentials.json or client_secret_*.json in backend or project root."""
    search_dirs = [settings.BASE_DIR, settings.PROJECT_ROOT]
    patterns = ["credentials.json", "client_secret*.json", "client_secrets*.json"]

    for directory in search_dirs:
        for pattern in patterns:
            matches = list(directory.glob(pattern))
            if matches:
                return matches[0]
    return None


def get_google_credentials() -> Tuple[Optional[str], Optional[str], Optional[str]]:
    """
    Resolve Google OAuth client ID and Secret from:
    1. Environment / Settings
    2. OS Keychain
    3. credentials.json file in backend or root
    Returns: (client_id, client_secret, source)
    """
    # 1. Environment / Settings
    if settings.GOOGLE_CLIENT_ID and settings.GOOGLE_CLIENT_SECRET:
        return settings.GOOGLE_CLIENT_ID, settings.GOOGLE_CLIENT_SECRET, "env"

    # 2. OS Keychain
    try:
        cid = keyring.get_password(settings.KEYRING_SERVICE_NAME, CLIENT_ID_KEY)
        csec = keyring.get_password(settings.KEYRING_SERVICE_NAME, CLIENT_SECRET_KEY)
        if cid and csec:
            return cid, csec, "keychain"
    except Exception:
        pass

    # 3. credentials.json file
    cred_file = _find_credentials_file()
    if cred_file and cred_file.exists():
        try:
            with open(cred_file, "r", encoding="utf-8") as f:
                data = json.load(f)
            # Standard Google client JSON format
            installed = data.get("installed") or data.get("web")
            if installed:
                cid = installed.get("client_id")
                csec = installed.get("client_secret")
                if cid and csec:
                    return cid, csec, f"file ({cred_file.name})"
        except Exception as e:
            logger.warning(f"Error parsing credentials file {cred_file}: {e}")

    return None, None, None


def get_pdf_passwords() -> List[str]:
    """Retrieve the list of stored PDF decryption passwords from the OS keychain."""
    try:
        raw = keyring.get_password(settings.KEYRING_SERVICE_NAME, PDF_PASSWORDS_KEY)
        if not raw:
            return []
        data = json.loads(raw)
        if isinstance(data, list):
            return [str(p) for p in data if isinstance(p, str) and p]
    except Exception as e:
        logger.warning(f"Failed to read PDF passwords from keychain: {e}")
    return []


def add_pdf_password(password: str) -> int:
    """Add a PDF password to the OS keychain list (deduplicated). Never logs the password."""
    pwd = password.strip()
    if not pwd:
        return len(get_pdf_passwords())
    passwords = get_pdf_passwords()
    if pwd not in passwords:
        passwords.append(pwd)
        keyring.set_password(settings.KEYRING_SERVICE_NAME, PDF_PASSWORDS_KEY, json.dumps(passwords))
        logger.info("Stored PDF password in OS keychain.")
    return len(passwords)


def delete_pdf_password(password: Optional[str] = None) -> int:
    """Remove a specific PDF password or clear all stored PDF passwords from the OS keychain."""
    if password is None:
        delete_pdf_passwords()
        return 0
    passwords = [p for p in get_pdf_passwords() if p != password]
    if not passwords:
        delete_pdf_passwords()
        return 0
    keyring.set_password(settings.KEYRING_SERVICE_NAME, PDF_PASSWORDS_KEY, json.dumps(passwords))
    return len(passwords)


def delete_pdf_passwords() -> None:
    """Delete all stored PDF passwords from the OS keychain."""
    try:
        keyring.delete_password(settings.KEYRING_SERVICE_NAME, PDF_PASSWORDS_KEY)
        logger.info("Deleted PDF passwords from OS keychain.")
    except Exception:
        pass
