import os
from pathlib import Path
from fastapi import APIRouter, HTTPException

from app.auth.keychain import delete_refresh_token, delete_user_email, delete_client_credentials
from app.auth.oauth import disconnect_gmail
from app.config import settings
from app.db.connection import get_db_path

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

    db_path = get_db_path()
    try:
        if db_path and Path(db_path).exists():
            Path(db_path).unlink()
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to delete DB: {e}")

    return {"message": "All data wiped: DB deleted, OAuth revoked, keychain cleared."}
