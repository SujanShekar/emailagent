from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from app.insights.recurring import detect_recurring, detect_anomalies
from app.ml.classifier import train_model, predict_category

router = APIRouter(prefix="/api/intelligence", tags=["intelligence"])


class PredictRequest(BaseModel):
    merchant: str = Field("", max_length=200, description="Merchant name")
    subject: str = Field("", max_length=300, description="Email subject")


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
async def predict(payload: PredictRequest):
    cat = predict_category(payload.merchant, payload.subject)
    return {"category": cat}
