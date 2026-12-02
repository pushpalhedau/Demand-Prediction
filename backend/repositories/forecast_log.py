"""Forecast log access: record forecasts, score them against actuals, summarise the track record. Tenant-scoped by RLS."""
from __future__ import annotations

import time
from datetime import UTC, datetime

import pandas as pd
from sqlalchemy import inspect
from sqlalchemy.dialects.postgresql import insert

from backend.db.connection import get_db_session
from backend.db.models import ForecastLog

_AVAILABLE = {"at": 0.0, "ok": False}
_RECHECK_SECONDS = 60.0


def _now():
    return datetime.now(UTC).replace(tzinfo=None)


def available() -> bool:
    """Does the forecast_log table exist? Cached for a minute so a missing table costs one cheap check, not an error per page."""
    now = time.monotonic()
    if now - _AVAILABLE["at"] < _RECHECK_SECONDS:
        return bool(_AVAILABLE["ok"])
    session = get_db_session()
    try:
        ok = bool(inspect(session.bind).has_table(ForecastLog.__tablename__))
    except Exception:  # noqa: BLE001 - any trouble reading the catalogue means "not available"
        ok = False
    finally:
        session.close()
    _AVAILABLE.update(at=now, ok=ok)
    return ok


def record(*, scope: str, target: str, method: str, origin_month, level_pct: int | None, rows: list[dict]) -> int:
    """Insert forecast points that are not already logged (the first forecast from an origin wins). Returns rows added."""
    if not rows or not available():
        return 0
    origin = pd.Timestamp(origin_month).date()
    values = [{"scope": scope, "target": target, "method": method, "origin_month": origin,
               "target_month": pd.Timestamp(r["month"]).date(), "horizon": int(r["horizon"]), "expected": float(r["expected"]),
               "low": None if r.get("low") is None else float(r["low"]),
               "high": None if r.get("high") is None else float(r["high"]), "level_pct": level_pct} for r in rows]
    session = get_db_session()
    try:
        result = session.execute(insert(ForecastLog).values(values).on_conflict_do_nothing(constraint="uq_forecast_log_point"))
        session.commit()
        return int(result.rowcount or 0)
    finally:
        session.close()


def score(*, scope: str, target: str, booked_monthly: pd.Series) -> int:
    """Fill in `actual` for logged months that are now fully booked. Returns rows scored."""
    if booked_monthly.empty or not available():
        return 0
    actual = {pd.Timestamp(k).date(): float(v) for k, v in booked_monthly.items()}
    session = get_db_session()
    try:
        rows = session.query(ForecastLog).filter(ForecastLog.scope == scope, ForecastLog.target == target,
                                                 ForecastLog.actual.is_(None), ForecastLog.target_month.in_(list(actual))).all()
        now = _now()
        for r in rows:
            r.actual, r.scored_at = actual[r.target_month], now
        session.commit()
        return len(rows)
    finally:
        session.close()


def track(*, scope: str, target: str) -> dict:
    """
    The track record so far: months logged and scored, the share of scored months inside their range, the average miss,
    and the earliest logged month still waiting for its actuals.
    """
    session = get_db_session()
    try:
        rows = session.query(ForecastLog).filter(ForecastLog.scope == scope, ForecastLog.target == target).all()
    finally:
        session.close()
    scored = [r for r in rows if r.actual is not None]
    waiting = sorted(r.target_month for r in rows if r.actual is None)
    ranged = [r for r in scored if r.low is not None and r.high is not None]
    inside = sum(1 for r in ranged if r.low <= r.actual <= r.high)
    nonzero = [r for r in scored if r.actual > 0]
    return {
        "logged": len(rows), "scored": len(scored), "with_range": len(ranged),
        "inside_range_pct": round(100 * inside / len(ranged)) if ranged else None,
        "avg_miss_pct": round(100 * sum(abs(r.expected - r.actual) / r.actual for r in nonzero) / len(nonzero), 1) if nonzero else None,
        "next_to_score": waiting[0].isoformat() if waiting else None,
    }
