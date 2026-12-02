from __future__ import annotations

import json

from fastapi import APIRouter, HTTPException, Query

from backend.api.deps import CurrentCustomer, Filters
from backend.api.serialize import to_jsonable
from backend.services import inventory

router = APIRouter(prefix="/inventory", tags=["inventory"])


@router.get("/stock-health")
def stock_health(caller: CurrentCustomer, filters: Filters, aged_days: int = 90, commit: str | None = Query(None, max_length=20000)):
    """Stock position and forecast coverage; with `commit` (approved stock-plan action ids) as it would stand if they were carried out."""
    return to_jsonable(inventory.stock_health(filters, aged_days, _commit_ids(commit)))


@router.get("/stock-plan")
def stock_plan(caller: CurrentCustomer, filters: Filters, commit: str | None = Query(None, max_length=20000)):
    """
    Order / hold / reduce per vehicle, sized by the measured forecast and the account's own assumptions. `commit` is a JSON list of
    action ids the dealer approved; the plan is returned as it would stand if they were carried out. Nothing is stored.
    """
    return to_jsonable(inventory.stock_plan(filters, _commit_ids(commit)))


def _commit_ids(raw: str | None) -> list[str]:
    if not raw:
        return []
    try:
        ids = json.loads(raw)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail="commit must be a JSON list of action ids") from exc
    if not isinstance(ids, list) or len(ids) > 300 or not all(isinstance(i, str) and 0 < len(i) <= 200 for i in ids):
        raise HTTPException(status_code=422, detail="commit must be a JSON list of action ids")
    return ids
