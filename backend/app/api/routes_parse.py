from typing import Any, Dict, List, Optional
from fastapi import APIRouter, BackgroundTasks, HTTPException, Query
from pydantic import BaseModel, Field

from app.db.connection import get_db
from app.parsing.pipeline import process_queued_candidate_emails
from app.ml.classifier import train_model

router = APIRouter(prefix="/api/parse", tags=["parse"])


class ParseStatsResponse(BaseModel):
    pending_count: int
    completed_count: int
    total_candidates: int
    transactions_count: int
    password_protected_count: int = 0


class CategoryUpdateRequest(BaseModel):
    category: str = Field(..., min_length=1, max_length=60, description="Category name (max 60 chars)")


@router.get("/stats", response_model=ParseStatsResponse)
async def get_parse_stats():
    with get_db() as conn:
        total = conn.execute("SELECT count(*) FROM candidate_emails;").fetchone()[0]
        pending = conn.execute("SELECT count(*) FROM candidate_emails WHERE status IN ('PENDING', 'pending', 'ERROR', 'error');").fetchone()[0]
        completed = conn.execute("SELECT count(*) FROM candidate_emails WHERE status IN ('COMPLETED', 'completed', 'processed', 'ignored');").fetchone()[0]
        tx_count = conn.execute("SELECT count(*) FROM transactions;").fetchone()[0]
        pwd_count = conn.execute("SELECT count(*) FROM candidate_emails WHERE status = 'PASSWORD_PROTECTED';").fetchone()[0]
    return ParseStatsResponse(
        pending_count=pending,
        completed_count=completed,
        total_candidates=total,
        transactions_count=tx_count,
        password_protected_count=pwd_count,
    )


@router.post("/process")
async def trigger_parsing_batch(
    background_tasks: BackgroundTasks,
    batch_size: int = Query(default=50, ge=1, le=250, description="Batch size (1-250)"),
):
    background_tasks.add_task(process_queued_candidate_emails, batch_size=batch_size)
    return {"message": f"Started processing batch of up to {batch_size} queued emails."}


@router.get("/transactions")
async def list_transactions(
    limit: int = Query(default=200, ge=1, le=1000, description="Max items to return (1-1000)"),
    offset: int = Query(default=0, ge=0, description="Offset for pagination"),
) -> Dict[str, Any]:
    with get_db() as conn:
        total = conn.execute("SELECT count(*) FROM transactions;").fetchone()[0]
        rows = conn.execute(
            """
            SELECT t.id, t.amount, t.currency, t.direction, t.category,
                   t.date, t.payment_method, t.reference_id, t.sender_email,
                   t.subject, t.confidence, t.verified, m.normalized_name AS merchant_name
            FROM transactions t
            LEFT JOIN merchants m ON t.merchant_id = m.id
            ORDER BY t.date DESC, t.created_at DESC
            LIMIT ? OFFSET ?;
            """,
            (limit, offset),
        ).fetchall()
        items = [
            {
                "id": r["id"],
                "merchant_name": r["merchant_name"] or "Unknown",
                "amount": r["amount"],
                "currency": r["currency"],
                "direction": r["direction"],
                "category": r["category"] or "General",
                "date": r["date"],
                "payment_method": r["payment_method"],
                "reference_id": r["reference_id"],
                "sender_email": r["sender_email"] or "unknown@sender",
                "subject": r["subject"] or "No Subject",
                "confidence": r["confidence"],
                "verified": bool(r["verified"]),
            }
            for r in rows
        ]
    return {"total": total, "limit": limit, "offset": offset, "items": items}


@router.patch("/transactions/{tx_id}/category")
async def update_category(tx_id: str, payload: CategoryUpdateRequest, background_tasks: BackgroundTasks):
    new_cat = payload.category.strip()
    if not new_cat:
        raise HTTPException(status_code=400, detail="Category cannot be empty.")
    with get_db() as conn:
        row = conn.execute("SELECT category FROM transactions WHERE id=?", (tx_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="transaction not found")
        old = row["category"]
        conn.execute("UPDATE transactions SET category=?, user_edited=1 WHERE id=?", (new_cat, tx_id))
        conn.execute(
            "INSERT INTO corrections (transaction_id, field, old_value, new_value) VALUES (?,?,?,?)",
            (tx_id, "category", old, new_cat),
        )
    # Offload retraining to background task to keep API response fast
    background_tasks.add_task(train_model)
    return {"id": tx_id, "category": new_cat}
