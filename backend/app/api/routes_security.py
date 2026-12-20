import os
from pathlib import Path
import shutil
from fastapi import APIRouter, HTTPException

from app.auth.keychain import (
    delete_client_credentials,
    delete_imap_credentials,
    delete_pdf_passwords,
    delete_refresh_token,
    delete_user_email,
)
from app.auth.oauth import disconnect_gmail
from app.config import settings
from app.db.connection import get_db_path
from app.db.encryption import delete_db_key

router = APIRouter(prefix="/api/security", tags=["security"])


@router.post("/wipe")
async def wipe_all_data():
    try:
        await disconnect_gmail()
    except Exception:
        pass
    delete_refresh_token()
    delete_user_email()
    delete_client_credentials()
    delete_imap_credentials()
    delete_pdf_passwords()
    delete_db_key()

    # Delete SQLite main database, WAL, and shared-memory files
    db_path = get_db_path()
    try:
        if db_path:
            for ext in ("", "-wal", "-shm"):
                f = Path(f"{db_path}{ext}")
                if f.exists():
                    f.unlink()
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to delete DB files: {e}")

    # Remove trained ML model cache if present
    ml_dir = settings.BASE_DIR / "data" / "ml"
    try:
        if ml_dir.exists():
            shutil.rmtree(ml_dir, ignore_errors=True)
    except Exception:
        pass

    return {"message": "All data wiped: DB & journal files deleted, DB key removed, OAuth revoked, keychain cleared."}
