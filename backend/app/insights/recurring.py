import statistics
from datetime import datetime, timedelta
from typing import Any, Dict, List

from app.db.connection import get_db


def detect_recurring() -> List[Dict[str, Any]]:
    with get_db() as conn:
        rows = conn.execute(
            """
            SELECT t.id, t.amount, t.currency, t.date, m.id AS merchant_id, m.normalized_name AS merchant
            FROM transactions t
            LEFT JOIN merchants m ON t.merchant_id = m.id
            ORDER BY m.normalized_name, t.date
            """
        ).fetchall()

    by_merchant: Dict[Any, List[dict]] = {}
    for r in rows:
        key = r["merchant"] or "Unknown"
        by_merchant.setdefault(key, []).append(
            {"id": r["id"], "amount": r["amount"], "currency": r["currency"], "date": r["date"], "merchant_id": r["merchant_id"]}
        )

    results = []
    for merchant, txs in by_merchant.items():
        if len(txs) < 2:
            continue
        dates = []
        for t in txs:
            try:
                dates.append(datetime.fromisoformat(t["date"].replace("Z", "+00:00")).date())
            except Exception:
                try:
                    dates.append(datetime.strptime(t["date"], "%Y-%m-%d").date())
                except Exception:
                    dates.append(None)
        intervals = []
        prev = None
        for d in dates:
            if d is None:
                continue
            if prev is not None:
                intervals.append((d - prev).days)
            prev = d
        if not intervals:
            continue
        avg_interval = sum(intervals) / len(intervals)
        if 25 <= avg_interval <= 35:
            amounts = [t["amount"] for t in txs]
            typical = statistics.median(amounts) if amounts else 0
            last_date = max(d for d in dates if d is not None)
            next_expected = (last_date + timedelta(days=round(avg_interval))).isoformat()
            results.append(
                {
                    "merchant": merchant,
                    "merchant_id": txs[0]["merchant_id"],
                    "period": "monthly",
                    "avg_interval_days": round(avg_interval, 1),
                    "typical_amount": round(typical, 2),
                    "currency": txs[0]["currency"],
                    "count": len(txs),
                    "next_expected": next_expected,
                    "status": "active",
                }
            )
    return results


def detect_anomalies() -> List[Dict[str, Any]]:
    with get_db() as conn:
        rows = conn.execute(
            """
            SELECT t.id, t.amount, t.currency, t.category, t.date, m.normalized_name AS merchant
            FROM transactions t
            LEFT JOIN merchants m ON t.merchant_id = m.id
            """
        ).fetchall()

    by_cat: Dict[str, List[dict]] = {}
    for r in rows:
        cat = r["category"] or "General"
        by_cat.setdefault(cat, []).append(dict(r))

    anomalies = []
    for cat, txs in by_cat.items():
        amounts = [t["amount"] for t in txs]
        if len(amounts) < 3:
            continue
        mean = statistics.mean(amounts)
        try:
            stdev = statistics.stdev(amounts)
        except statistics.StatisticsError:
            stdev = 0.0
        if stdev == 0:
            continue
        for t in txs:
            z = (t["amount"] - mean) / stdev
            if z > 2.0:
                anomalies.append(
                    {
                        "transaction_id": t["id"],
                        "merchant": t["merchant"] or "Unknown",
                        "category": cat,
                        "amount": t["amount"],
                        "currency": t["currency"],
                        "date": t["date"],
                        "z_score": round(z, 2),
                        "reason": "Unusually large charge for category",
                    }
                )
    return anomalies
