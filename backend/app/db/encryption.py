import logging
import secrets
from typing import Optional
import keyring

from app.config import settings

logger = logging.getLogger(__name__)

DB_KEY_USER = "db_encryption_key"


def get_or_create_db_key() -> str:
    """
    Retrieve the database encryption key from the OS keychain,
    or generate a secure 256-bit random hex key and store it.
    """
    try:
        key = keyring.get_password(settings.KEYRING_SERVICE_NAME, DB_KEY_USER)
        if key:
            return key
    except Exception as e:
        logger.warning(f"Error reading DB key from keychain: {e}")

    # Generate a cryptographically secure 256-bit key
    new_key = secrets.token_hex(32)
    try:
        keyring.set_password(settings.KEYRING_SERVICE_NAME, DB_KEY_USER, new_key)
        logger.info("Generated and stored new database encryption key in OS keychain.")
    except Exception as e:
        logger.error(f"Failed to store database key in OS keychain: {e}")

    return new_key


def delete_db_key() -> None:
    """Remove the database encryption key from the OS keychain."""
    try:
        keyring.delete_password(settings.KEYRING_SERVICE_NAME, DB_KEY_USER)
        logger.info("Deleted database encryption key from OS keychain.")
    except Exception:
        pass
