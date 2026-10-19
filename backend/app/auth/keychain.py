import glob
import json
import logging
from pathlib import Path
from typing import Optional, Tuple
import keyring
from app.config import settings

logger = logging.getLogger(__name__)

REFRESH_TOKEN_KEY = "refresh_token"
CLIENT_ID_KEY = "google_client_id"
CLIENT_SECRET_KEY = "google_client_secret"
USER_EMAIL_KEY = "user_email"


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
