from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

from backend.api.deps import CurrentCustomer, Filters
from backend.api.serialize import to_jsonable
from backend.services import pricing

router = APIRouter(prefix="/pricing", tags=["pricing"])


def _us_only(caller: CurrentCustomer) -> None:
    if not pricing.supported(caller.profile):
        raise HTTPException(status_code=404, detail="Market pricing is not available for this account.")


class ModelRef(BaseModel):
    brand: Annotated[str, Field(max_length=120)]
    model: Annotated[str, Field(max_length=120)]


class RefreshRequest(BaseModel):
    models: Annotated[list[ModelRef] | None, Field(max_length=25)] = None
    force: bool = False


@router.get("/overview")
def overview(caller: CurrentCustomer, filters: Filters):
    """Our price per model against local dealers' advertised prices, with a suggested price."""
    _us_only(caller)
    return to_jsonable(pricing.overview(filters))


@router.get("/plan")
def plan(caller: CurrentCustomer, filters: Filters):
    """The pricing step of the monthly plan: price moves worth making, from stored market data only (never a paid call)."""
    _us_only(caller)
    return to_jsonable(pricing.plan_step(filters))


@router.get("/detail")
def detail(caller: CurrentCustomer, filters: Filters, brand: Annotated[str, Query(max_length=120)],
           model: Annotated[str, Query(max_length=120)]):
    """The verified competitor listings behind one model's market price, each linking to its source."""
    _us_only(caller)
    return to_jsonable(pricing.detail(brand, model, filters))


@router.post("/refresh")
def refresh(body: RefreshRequest, caller: CurrentCustomer, filters: Filters):
    """Start reading competitor listings (a paid, capped, background job). Poll /refresh-status."""
    _us_only(caller)
    models = [(m.brand, m.model) for m in body.models] if body.models else None
    return to_jsonable(pricing.start_refresh(filters, models, body.force))


@router.get("/refresh-status")
def refresh_status(caller: CurrentCustomer):
    _us_only(caller)
    return to_jsonable(pricing.refresh_status())
