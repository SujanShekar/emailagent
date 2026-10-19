from contextlib import contextmanager
import logging
from pathlib import Path
from typing import Generator
import sqlcipher3

from app.config import settings
from app.db.encryption import get_or_create_db_key

logger = logging.getLogger(__name__)


def get_db_path() -> Path:
    """Return the path to the encrypted SQLite database file."""
    data_dir = settings.BASE_DIR / "data"
    data_dir.mkdir(parents=True, exist_ok=True)
    return data_dir / "dashboard.encrypted.db"


def get_db_connection() -> sqlcipher3.Connection:
    """
    Open and unlock an encrypted SQLCipher connection using the key from the OS keychain.
    """
    key = get_or_create_db_key()
    db_path = get_db_path()

    conn = sqlcipher3.connect(str(db_path))
    # Pass key to SQLCipher
    conn.execute(f"PRAGMA key = '{key}';")
    conn.execute("PRAGMA cipher_compatibility = 4;")
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.row_factory = sqlcipher3.Row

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
