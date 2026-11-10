from contextlib import contextmanager
import logging
import os
from pathlib import Path
from typing import Generator
import re
import sqlcipher3

from app.config import settings
from app.db.encryption import get_or_create_db_key

logger = logging.getLogger(__name__)


def get_db_path() -> Path:
    """
    Return the path to the encrypted SQLite database file.
    Ensures strict OS file permissions (0700 for directory).
    """
    data_dir = settings.BASE_DIR / "data"
    data_dir.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(data_dir, 0o700)
    except Exception:
        pass
    return data_dir / "dashboard.encrypted.db"


def get_db_connection() -> sqlcipher3.Connection:
    """
    Open and unlock an encrypted SQLCipher connection using the key from the OS keychain.
    Configures WAL mode, busy timeout, and tight file permissions.
    """
    key = get_or_create_db_key()
    # Validate key strictly: must be 64-char hexadecimal string (256-bit)
    if not re.fullmatch(r"^[a-fA-F0-9]{64}$", key):
        logger.error("Database key from keychain is not a valid 64-character hex string.")
        raise ValueError("Invalid database encryption key format.")

    db_path = get_db_path()

    conn = sqlcipher3.connect(str(db_path), timeout=10.0)
    # Pass key to SQLCipher (using verified 64-char hex key)
    conn.execute(f"PRAGMA key = '{key}';")
    conn.execute("PRAGMA cipher_compatibility = 4;")
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.execute("PRAGMA journal_mode = WAL;")
    conn.execute("PRAGMA busy_timeout = 5000;")
    conn.row_factory = sqlcipher3.Row

    # Restrict file permissions of the db file to owner read/write only (0600)
    try:
        if db_path.exists():
            os.chmod(db_path, 0o600)
    except Exception:
        pass

    # Verify key unlocks database successfully
    try:
        conn.execute("SELECT count(*) FROM sqlite_master;").fetchone()
    except Exception as e:
        conn.close()
        logger.error(f"Failed to unlock SQLCipher database with keychain key: {e}")
        raise RuntimeError("SQLCipher failed to unlock database with the stored key.") from e

    return conn


@contextmanager
def get_db() -> Generator[sqlcipher3.Connection, None, None]:
    """Context manager for obtaining a managed database connection."""
    conn = get_db_connection()
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
