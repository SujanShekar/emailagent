from fastapi import APIRouter, HTTPException
from app.insights.recurring import detect_recurring, detect_anomalies
from app.ml.classifier import train_model, predict_category

router = APIRouter(prefix="/api/intelligence", tags=["intelligence"])


@router.get("/recurring")
async def get_recurring():
    return {"items": detect_recurring()}


@router.get("/anomalies")
async def get_anomalies():
    return {"items": detect_anomalies()}


@router.post("/classifier/train")
async def train_classifier():
    return train_model()


@router.post("/classifier/predict")
async def predict(payload: dict):
    merchant = payload.get("merchant", "")
    subject = payload.get("subject", "")
    cat = predict_category(merchant, subject)
    return {"category": cat}
