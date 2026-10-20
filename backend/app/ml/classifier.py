import os
import joblib
from pathlib import Path
from typing import Any, Dict, List, Optional

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import Pipeline

from app.db.connection import get_db

MODEL_DIR = Path(__file__).resolve().parent.parent / "data" / "ml"
MODEL_PATH = MODEL_DIR / "classifier.joblib"


def _build_training_data() -> List[tuple]:
    with get_db() as conn:
        rows = conn.execute(
            """
            SELECT t.category, m.normalized_name AS merchant, t.id
            FROM transactions t
            LEFT JOIN merchants m ON t.merchant_id = m.id
            """
        ).fetchall()
        corr = conn.execute(
            "SELECT transaction_id, new_value FROM corrections WHERE field='category'"
        ).fetchall()

    corrected = {r["transaction_id"]: r["new_value"] for r in corr}

    data = []
    for r in rows:
        cat = corrected.get(r["id"], r["category"])
        if not cat:
            continue
        text = f"{r['merchant'] or ''}".lower()
        data.append((text, cat))
    return data


def train_model() -> Dict[str, Any]:
    data = _build_training_data()
    if len(data) < 5:
        return {"status": "insufficient_data", "samples": len(data)}
    X = [d[0] for d in data]
    y = [d[1] for d in data]
    if len(set(y)) < 2:
        return {"status": "insufficient_classes", "samples": len(data)}

    pipe = Pipeline(
        [
            ("tfidf", TfidfVectorizer(lowercase=True)),
            ("clf", LogisticRegression(max_iter=1000)),
        ]
    )
    pipe.fit(X, y)
    MODEL_DIR.mkdir(parents=True, exist_ok=True)
    joblib.dump(pipe, MODEL_PATH)
    return {"status": "trained", "samples": len(data), "classes": sorted(set(y))}


def predict_category(merchant: str, subject: str = "") -> Optional[str]:
    if not MODEL_PATH.exists():
        return None
    try:
        pipe = joblib.load(MODEL_PATH)
        text = f"{merchant} {subject}".lower().strip()
        if not text:
            return None
        return str(pipe.predict([text])[0])
    except Exception:
        return None
