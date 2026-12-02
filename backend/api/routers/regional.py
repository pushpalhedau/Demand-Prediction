from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, HTTPException, Path

from backend.api.deps import CurrentCustomer, Filters
from backend.api.serialize import to_jsonable
from backend.services import stores

router = APIRouter(prefix="/regional", tags=["regional"])


@router.get("/scorecard")
def scorecard(caller: CurrentCustomer, filters: Filters):
    """Every rooftop's units, revenue, pace against its own target, growth and showroom conversion."""
    return to_jsonable(stores.scorecard(filters))


@router.get("/store/{dealer_id}")
def store(caller: CurrentCustomer, filters: Filters, dealer_id: Annotated[str, Path(max_length=120)]):
    """One rooftop's scorecard row, its rank among the stores in scope on volume, pace and growth, and the group's own figures."""
    detail = stores.store_detail(filters, dealer_id)
    if detail["status"] == "not_found":
        raise HTTPException(status_code=404, detail="No such store in this view.")
    return to_jsonable(detail)
