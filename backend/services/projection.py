"""
The one projection every page uses.

Before this, four screens projected the future with an old seasonal run-rate model while the Monthly Plan used the measured
forecast, so the Overview, the year-end view and the Plan could tell different stories. Now they all come through here:

  * the whole group, unfiltered: the precomputed forecast the Monthly Plan shows (the same numbers), when it matches the data;
  * anything else (a brand, a region, a date window): the same method run on that series (the fast baselines), so the rule is
    the same even where the precomputed result does not apply;
  * too little history for either (under two years): the old run-rate, so short accounts still get a line.

Results are cached for ten minutes per account and series, because one page asks several times.
"""
from __future__ import annotations

import threading
import time

import pandas as pd

from backend.analytics import decision_engine as engine
from backend.core.request_context import current_tenant_id
from backend.ml import champion as champ
from backend.ml import champion_store
from backend.tenancy.capabilities import get_capabilities

SCOPE_KEYS = ("region", "city", "brand", "vehicle_category", "fuel_type", "store")
_TTL = 600.0
_cache: dict[tuple, tuple[float, pd.Series]] = {}
_lock = threading.Lock()


def is_group_scope(filters: dict | None) -> bool:
    """No brand, region, city, segment, fuel or single-store narrowing: the whole group."""
    return not any((filters or {}).get(k) for k in SCOPE_KEYS)


def is_full_view(filters: dict | None) -> bool:
    """The whole group over its whole history (the default view): the only view the precomputed forecast describes."""
    if not is_group_scope(filters):
        return False
    try:
        caps = get_capabilities()
    except Exception:  # noqa: BLE001
        return False
    f = filters or {}
    return bool(f.get("start_date") == caps.get("first_sale") and f.get("end_date") == caps.get("last_sale"))


def clear_cache() -> None:
    with _lock:
        _cache.clear()


def _drop_partial(s: pd.Series) -> pd.Series:
    """A half-booked last month would read as a collapse (same rule the old model used)."""
    if len(s) >= 14 and s.iloc[-1] < 0.55 * s.iloc[-13:-1].mean():
        return s.iloc[:-1]
    return s


def _compute(s: pd.Series, months_ahead: int, target: str | None, group_scope: bool) -> pd.Series | None:
    tenant = current_tenant_id()
    if group_scope and target and tenant is not None and months_ahead <= champion_store.STORED_HORIZON:
        stored = champion_store.lookup(tenant, target, s)
        if stored is not None:
            return stored.forecast["expected"].iloc[:months_ahead].astype(float)
    result = champ.select_champion(s, models=champ.FAST_CANDIDATES)
    if result.champion is None:
        return None
    return champ.predict(s, result, horizon=months_ahead)["expected"].astype(float)


def project(series: pd.Series, months_ahead: int = 12, *, target: str | None = None, group_scope: bool = False) -> pd.Series:
    """
    The next `months_ahead` months of a monthly series (month-start index). `target` ("units_sold" or "total_revenue_incl_tax")
    and `group_scope` say whether the precomputed whole-group forecast may be used; leave them off for anything narrower.
    """
    if months_ahead <= 0:
        return pd.Series(dtype=float)
    s = _drop_partial(series.dropna().sort_index().astype(float))
    if len(s) < champ.MIN_MONTHS_BASELINE:
        return engine.project_series(series, months_ahead)

    tenant = current_tenant_id()
    key = (str(tenant), target if group_scope else None, bool(group_scope), months_ahead, len(s), s.index[-1],
           int(pd.util.hash_pandas_object(s, index=True).sum() % (1 << 61)))
    now = time.monotonic()
    with _lock:
        hit = _cache.get(key)
        if hit and now - hit[0] < _TTL:
            return hit[1].copy()
    out = _compute(s, months_ahead, target, group_scope)
    if out is None or out.empty:
        return engine.project_series(series, months_ahead)
    with _lock:
        _cache[key] = (now, out.copy())
        if len(_cache) > 256:
            _cache.pop(next(iter(_cache)))
    return out
