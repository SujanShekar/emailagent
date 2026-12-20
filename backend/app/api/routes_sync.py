import asyncio
from typing import Any, Dict, List, Optional
from fastapi import APIRouter, BackgroundTasks, HTTPException, Query
from pydantic import BaseModel

from app.auth.keychain import get_refresh_token
from app.db.connection import get_db
from app.sync.sync_engine import sync_engine

router = APIRouter(prefix="/api/sync", tags=["sync"])


class SyncStatusResponse(BaseModel):
    authenticated: bool
    activity: str
    progress_message: str
    backfill_status: str
    history_id: Optional[str] = None
    last_synced_at: Optional[str] = None
    candidate_count: int
    processed_count: int
    last_error: Optional[str] = None
    next_poll_at: Optional[str] = None


class CandidateEmailItem(BaseModel):
    message_id: str
    thread_id: Optional[str] = None
    status: str
    created_at: Optional[str] = None


@router.get("/status", response_model=SyncStatusResponse)
async def get_sync_status():
    """Retrieve the current Gmail sync status, candidate counts, and scheduler state."""
    return sync_engine.get_status()


@router.post("/trigger")
async def trigger_sync(background_tasks: BackgroundTasks):
    """
    Manually trigger sync.
    If IMAP configured, runs IMAP sync; otherwise runs Gmail OAuth backfill/polling.
    """
    from app.auth.keychain import get_imap_credentials
    _, imap_user, _, _, _, _ = get_imap_credentials()

    if imap_user:
        background_tasks.add_task(sync_engine.run_imap_sync)
        return {"message": "Started IMAP mailbox sync in background."}

    if not get_refresh_token():
        raise HTTPException(status_code=400, detail="Cannot sync: No email account connected (OAuth or IMAP).")

    status = sync_engine.get_status()
    if status["activity"] in ("backfilling", "polling"):
        return {"message": f"Sync already in progress ({status['activity']}).", "status": status}

    if status["backfill_status"] != "completed":
        background_tasks.add_task(sync_engine.run_backfill)
        return {"message": "Started historical email backfill in background."}
    else:
        background_tasks.add_task(sync_engine.run_incremental_poll)
        return {"message": "Started incremental history sync in background."}


@router.post("/backfill")
async def trigger_backfill(background_tasks: BackgroundTasks):
    """Explicitly re-run historical backfill query."""
    if not get_refresh_token():
        raise HTTPException(status_code=400, detail="Cannot sync: Gmail account is not connected.")

    status = sync_engine.get_status()
    if status["activity"] in ("backfilling", "polling"):
        return {"message": f"Sync already in progress ({status['activity']})."}

    background_tasks.add_task(sync_engine.run_backfill)
    return {"message": "Triggered historical backfill in background."}


@router.get("/candidates")
async def get_candidate_messages(
    limit: int = Query(default=50, ge=1, le=500, description="Max candidate messages (1-500)"),
    offset: int = Query(default=0, ge=0, description="Offset for pagination"),
) -> Dict[str, Any]:
    """Retrieve list of candidate payment emails discovered so far."""
    with get_db() as conn:
        total = conn.execute("SELECT count(*) FROM candidate_emails;").fetchone()[0]
        rows = conn.execute(
            """
            SELECT message_id, thread_id, status, created_at
            FROM candidate_emails
            ORDER BY created_at DESC
            LIMIT ? OFFSET ?;
            """,
            (limit, offset),
        ).fetchall()

        items = [
            {
                "message_id": r["message_id"],
                "thread_id": r["thread_id"],
                "status": r["status"],
                "created_at": r["created_at"],
            }
            for r in rows
        ]

    return {
        "total": total,
        "limit": limit,
        "offset": offset,
        "items": items,
    }
