"""
Market Price Comparison: our price against what local dealers are advertising on Cars.com, Autotrader and
CarGurus, with a suggested price. Competitor data is read with OpenAI web search and verified in code before use.

A refresh costs money (tokens plus web-search calls), so it is explicit, capped per run, cached per model and
only ever runs one at a time per account. It runs in a background thread; `refresh_status` reports progress.
"""
from __future__ import annotations

import contextvars
import datetime as dt
import json
import threading
from concurrent.futures import ThreadPoolExecutor

import pandas as pd

from backend.core.config import get_settings
from backend.core.errors import AppError
from backend.core.log import get_logger
from backend.core.request_context import TenantProfile, require_tenant_id, tenant_context
from backend.db.session import session_scope
from backend.pricing import llm_fetcher
from backend.pricing.engine import recommend
from backend.pricing.sources import DISCLAIMER, SOURCES
from backend.pricing.validation import listing_key, market_stats, norm, verify
from backend.repositories import pricing as repo

_log = get_logger("predictax.pricing")

__all__ = ["detail", "import_listings", "market_hints", "overview", "plan_step", "refresh_status", "start_refresh", "supported"]

MAX_ROWS = 200                  # every model we sold in the window, not just a top slice
MIN_LISTINGS = 3                # fewer verified listings than this is not a market read
FRESH_DAYS = 30                 # listings older than this no longer count towards the market read
_MAX_PARALLEL = 3
_jobs: dict[str, dict] = {}     # tenant id -> progress of the latest refresh (in this process)
_lock = threading.Lock()


def supported(profile: TenantProfile | None) -> bool:
    """The comparison reads US listing sites, so it is offered to US-dollar accounts only."""
    return bool(profile and profile.currency == "USD")


def _now() -> dt.datetime:
    return dt.datetime.now(dt.UTC).replace(tzinfo=None)


def _clean(value):
    return None if value is None or (isinstance(value, float) and pd.isna(value)) else value


def _market(listings: pd.DataFrame, brand: str, model: str) -> dict:
    sub = listings[(listings["brand"] == brand) & (listings["model"] == model)] if not listings.empty else listings
    return market_stats(sub["price"].tolist(), sub["source"].nunique()) if len(sub) else {"n": 0, "confidence": "none"}


def _compute(filters: dict) -> tuple[dict, list[dict]]:
    """The shared read behind every price view: per-model position, market read and recommendation. No network, no cost."""
    s = get_settings()
    now = _now()
    with session_scope() as db:
        pos = repo.our_position(db, filters)
        listings = repo.listings_frame(db, region=filters.get("region"), since=now - dt.timedelta(days=FRESH_DAYS))
        delisted = repo.delisted_counts(db, now - dt.timedelta(days=FRESH_DAYS))
        runs = repo.runs_frame(db, now - dt.timedelta(days=FRESH_DAYS))
    base = {"disclaimer": DISCLAIMER, "sources": [{"key": k, **v} for k, v in SOURCES.items()],
            "assumptions": {"est_cost_pct_of_msrp": s.price_est_cost_pct_of_msrp, "min_margin_pct": s.price_min_margin_pct},
            "configured": _configured(), "quality": _quality(runs)}
    if pos.empty:
        return base, []

    last_checked = runs.groupby(["brand", "model"])["created_at"].max().to_dict() if not runs.empty else {}
    rows = []
    for r in pos.head(MAX_ROWS).itertuples(index=False):
        market = _market(listings, r.brand, r.model)
        rec = recommend(our_price=_clean(r.our_price), msrp=_clean(r.msrp), market=market,
                        days_in_stock=_clean(r.days_in_stock), overstock_share=_clean(r.overstock_share),
                        days_of_supply=_clean(r.days_of_supply), est_cost_pct=s.price_est_cost_pct_of_msrp,
                        min_margin_pct=s.price_min_margin_pct)
        rows.append({
            "brand": r.brand, "model": r.model, "units": int(r.units or 0), "our_price": _clean(r.our_price),
            "msrp": _clean(r.msrp), "stock": _clean(r.stock), "days_in_stock": _clean(r.days_in_stock),
            "days_of_supply": _clean(r.days_of_supply), "market": market, "rec": rec,
            "delisted": delisted.get((r.brand, r.model), 0), "last_checked": last_checked.get((r.brand, r.model)),
        })
    return base, rows


def overview(filters: dict) -> dict:
    base, rows = _compute(filters)
    if not rows:
        return {**base, "status": "no_sales", "rows": []}
    compared = [x for x in rows if x["rec"]["action"] != "insufficient"]
    return {**base, "status": "ok", "rows": rows, "summary": {
        "models": len(rows), "compared": len(compared),
        "lower": sum(1 for x in compared if x["rec"]["action"] == "lower"),
        "raise": sum(1 for x in compared if x["rec"]["action"] == "raise"),
        "hold": sum(1 for x in compared if x["rec"]["action"] == "hold"),
        "avg_gap_pct": (sum(x["rec"]["gap_pct"] for x in compared) / len(compared)) if compared else None,
        "last_refresh": max((x["last_checked"] for x in rows if x["last_checked"] is not None), default=None),
    }}


# ── the pricing step inside the stock plan ─────────────────────────────────────────────────────────────────

MOVES_SHOWN = 6


def _move(x: dict) -> dict:
    """One price move with the money it is worth, from the model's own sales and stock (never a market guess)."""
    rec, monthly = x["rec"], (x["units"] or 0) / 3.0           # units sold over the 90-day window -> per month
    change, stock = rec.get("change") or 0.0, x.get("stock") or 0.0
    raising = rec["action"] == "raise"
    return {
        "brand": x["brand"], "model": x["model"], "action": rec["action"], "reason": rec["reason"],
        "our_price": x["our_price"], "median": x["market"].get("median"), "suggested_price": rec["suggested_price"],
        "change": change, "change_pct": rec.get("change_pct"), "gap_pct": rec.get("gap_pct"),
        "floor_limited": rec.get("floor_limited", False), "est_margin_pct": rec.get("est_margin_pct"),
        "confidence": x["market"].get("confidence"), "listings": x["market"].get("n", 0),
        "monthly_units": round(monthly, 1), "stock": stock, "days_in_stock": x.get("days_in_stock"),
        "days_of_supply": x.get("days_of_supply"),
        # Raising: extra gross a month if volume holds. Lowering: what the cut gives up on the cars already on the lot.
        "monthly_upside": round(change * monthly, 0) if raising else None,
        "stock_giveup": round(abs(change) * stock, 0) if not raising else None,
        "weight": abs(change) * (monthly if raising else stock),
    }


def plan_step(filters: dict) -> dict:
    """The pricing step of the monthly plan: where our prices sit against the local market and what to change first."""
    base, rows = _compute(filters)
    if not rows:
        return {"status": "no_sales", "configured": base["configured"]}
    compared = [x for x in rows if x["rec"]["action"] != "insufficient"]
    if not compared:
        return {"status": "no_market", "configured": base["configured"], "models": len(rows)}
    moves = sorted((_move(x) for x in compared if x["rec"]["action"] in ("lower", "raise")), key=lambda m: -m["weight"])
    last = max((x["last_checked"] for x in rows if x["last_checked"] is not None), default=None)
    return {
        "status": "ok", "configured": base["configured"], "models": len(rows), "compared": len(compared),
        "lower": sum(1 for m in moves if m["action"] == "lower"), "raise": sum(1 for m in moves if m["action"] == "raise"),
        "hold": sum(1 for x in compared if x["rec"]["action"] == "hold"),
        "monthly_upside": sum(m["monthly_upside"] or 0 for m in moves),
        "stock_giveup": sum(m["stock_giveup"] or 0 for m in moves),
        "avg_gap_pct": sum(x["rec"]["gap_pct"] for x in compared) / len(compared),
        "last_refresh": last, "age_days": (_now() - last).days if last is not None else None,
        "moves": moves[:MOVES_SHOWN], "assumptions": base["assumptions"],
    }


def market_hints(filters: dict, vehicle_ids: list[str]) -> dict[str, dict]:
    """vehicle_id -> the market read for that vehicle's model, to sit beside a stock decision. Only models with a usable read."""
    if not vehicle_ids:
        return {}
    with session_scope() as db:
        ids = repo.vehicle_models(db, list(vehicle_ids))
    if not ids:
        return {}
    _, rows = _compute(filters)
    by_model = {(x["brand"], x["model"]): x for x in rows if x["rec"]["action"] != "insufficient"}
    out: dict[str, dict] = {}
    for vid, key in ids.items():
        x = by_model.get(key)
        if x is None:
            continue
        out[vid] = {"our_price": x["our_price"], "median": x["market"].get("median"), "p25": x["market"].get("p25"),
                    "listings": x["market"].get("n", 0), "confidence": x["market"].get("confidence"),
                    "gap_pct": x["rec"].get("gap_pct"), "action": x["rec"]["action"], "reason": x["rec"]["reason"],
                    "suggested_price": x["rec"]["suggested_price"], "floor_price": x["rec"].get("floor_price"),
                    "floor_limited": x["rec"].get("floor_limited", False)}
    return out


def _configured() -> bool:
    key = get_settings().openai_api_key
    return bool(key) and not key.startswith("sk-dummy")


def _quality(runs: pd.DataFrame) -> dict:
    """How much of what the model returned survived verification, over the last 30 days of refreshes."""
    if runs.empty:
        return {"runs": 0, "proposed": 0, "verified": 0, "verified_pct": None, "rejections": {}}
    reasons: dict[str, int] = {}
    for blob in runs["reject_reasons"].dropna():
        for k, v in json.loads(blob).items():
            reasons[k] = reasons.get(k, 0) + int(v)
    proposed, verified = int(runs["proposed"].sum()), int(runs["verified"].sum())
    return {"runs": len(runs), "failed": int((runs["status"] == "failed").sum()), "proposed": proposed,
            "verified": verified, "verified_pct": (verified / proposed * 100) if proposed else None,
            "rejections": dict(sorted(reasons.items(), key=lambda kv: -kv[1]))}


def detail(brand: str, model: str, filters: dict) -> dict:
    now = _now()
    with session_scope() as db:
        active = repo.listings_frame(db, brand=brand, model=model, region=filters.get("region"),
                                     since=now - dt.timedelta(days=FRESH_DAYS))
        gone = repo.listings_frame(db, brand=brand, model=model, region=filters.get("region"), active=False,
                                   since=now - dt.timedelta(days=FRESH_DAYS))
    cols = ["source", "url", "trim", "year", "price", "dealer_name", "location", "region", "first_seen", "last_seen"]
    return {"brand": brand, "model": model, "disclaimer": DISCLAIMER,
            "market": market_stats(active["price"].tolist(), active["source"].nunique()) if len(active) else {"n": 0},
            "listings": active[cols] if len(active) else [], "delisted": gone[cols] if len(gone) else []}


# ── import (listings gathered outside the app, e.g. by a web-search session) ───────────────────────────────

IMPORT_LABEL = "claude-code-web-search"


def import_listings(items: list[dict]) -> dict:
    """
    Store listings collected outside the app. They go through the same checks as a paid refresh (the quoted evidence must contain the
    price, new vehicle, right brand and model, plausible price against our MSRP, duplicates and outliers dropped) and are saved,
    so the Price page and the plan read them from the database with no network call. Returns what survived, per model.
    """
    by_model: dict[tuple[str, str], list[dict]] = {}
    for it in items:
        if it.get("brand") and it.get("model"):
            by_model.setdefault((it["brand"], it["model"]), []).append(it)
    year, summary = dt.date.today().year, []
    for (brand, model), raw in by_model.items():
        with session_scope() as db:
            pos = repo.our_position(db, {})
            catalog = frozenset(norm(m) for m in repo.catalog_models(db, brand))
        match = pos[(pos["brand"] == brand) & (pos["model"] == model)]
        msrp = _clean(match["msrp"].iloc[0]) if len(match) else None
        cited = {listing_key(x["url"]) for x in raw if x.get("url")}
        checked = verify(raw, brand=brand, model=model, msrp=msrp, cited=cited, catalog=catalog, current_year=year,
                         open_sources=True)
        with session_scope() as db:
            run = repo.add_run(db, brand=brand, model=model, region=None, llm_model=IMPORT_LABEL,
                               status="ok" if checked.accepted else "no_listings", proposed=len(raw),
                               verified=len(checked.accepted), rejected=checked.rejected,
                               reject_reasons=json.dumps(dict(checked.reasons)), sources_consulted=len(cited))
            if checked.accepted:
                repo.upsert_listings(db, run.id, brand, model, [vars(v) for v in checked.accepted], _now())
            db.commit()
        summary.append({"brand": brand, "model": model, "proposed": len(raw), "verified": len(checked.accepted),
                        "rejected": dict(checked.reasons)})
    return {"models": summary, "verified": sum(x["verified"] for x in summary), "proposed": sum(x["proposed"] for x in summary)}


# ── refresh ────────────────────────────────────────────────────────────────────────────────────────────────

def refresh_status() -> dict:
    return dict(_jobs.get(str(require_tenant_id()), {"state": "idle"}))


def start_refresh(filters: dict, models: list[tuple[str, str]] | None, force: bool) -> dict:
    """Start a refresh for the named models (or the top sellers) in a background thread."""
    if not _configured():
        raise AppError("Market pricing is not configured: set OPENAI_API_KEY on the server.")
    s = get_settings()
    tenant = require_tenant_id()
    with session_scope() as db:
        pos = repo.our_position(db, filters)
        if pos.empty:
            raise AppError("There are no sales to compare yet.")
        wanted = pos if models is None else pos[[(b, m) in set(models) for b, m in zip(pos["brand"], pos["model"])]]
        fresh_after = _now() - dt.timedelta(hours=s.price_cache_hours)
        todo = []
        for r in wanted.itertuples(index=False):
            run = repo.latest_run(db, r.brand, r.model)
            if not force and run and run.status != "failed" and run.created_at >= fresh_after:
                continue
            todo.append({"brand": r.brand, "model": r.model, "msrp": _clean(r.msrp)})
    todo = todo[: s.price_max_models_per_run]
    if not todo:
        return {"state": "idle", "total": 0, "message": "up_to_date"}

    with _lock:
        if _jobs.get(str(tenant), {}).get("state") == "running":
            raise AppError("A price refresh is already running for this account.")
        _jobs[str(tenant)] = {"state": "running", "total": len(todo), "done": 0, "started": _now().isoformat(),
                              "models": [f"{t['brand']} {t['model']}" for t in todo]}
    ctx = contextvars.copy_context()
    threading.Thread(target=ctx.run, args=(_run_job, tenant, todo), daemon=True, name="price-refresh").start()
    return dict(_jobs[str(tenant)])


def _run_job(tenant, todo: list[dict]) -> None:
    key = str(tenant)
    try:
        with tenant_context(tenant), ThreadPoolExecutor(max_workers=_MAX_PARALLEL) as pool:
            def work(item: dict) -> None:
                try:
                    _refresh_model(item)
                except Exception:                           # one model failing must not stop the others
                    _log.exception("Price refresh failed for %s %s", item["brand"], item["model"])
                finally:
                    with _lock:
                        _jobs[key]["done"] += 1
            # Pool threads start with an empty context, so each task carries its own copy of this one, which is
            # what holds the tenant; without it row-level security hides every row and blocks every insert.
            futures = [pool.submit(contextvars.copy_context().run, work, item) for item in todo]
            for f in futures:
                f.result()
        state = "done"
    except Exception:
        _log.exception("Price refresh crashed")
        state = "failed"
    with _lock:
        _jobs[key].update({"state": state, "finished": _now().isoformat()})


def _refresh_model(item: dict) -> None:
    brand, model, msrp = item["brand"], item["model"], item["msrp"]
    s = get_settings()
    with session_scope() as db:
        state, city = repo.top_region(db, brand, model)
        catalog = frozenset(norm(m) for m in repo.catalog_models(db, brand))
    year = dt.date.today().year
    run = {"brand": brand, "model": model, "region": state, "llm_model": s.openai_pricing_model}
    fetched = result = None
    in_tokens = out_tokens = 0
    try:
        # Search around where we sell the model first. If that verifies fewer than 3 listings (few dealers nearby,
        # or the model cited pages it did not price), widen to neighbouring states and then the whole country, and
        # keep whichever attempt verified more. Tokens are summed so the stored cost is the real one.
        for wide in (False, True):
            got = llm_fetcher.fetch_listings(brand=brand, model=model, msrp=msrp, state=state, city=city, year=year,
                                             wide=wide)
            in_tokens += got.input_tokens or 0
            out_tokens += got.output_tokens or 0
            checked = verify(got.raw, brand=brand, model=model, msrp=msrp, cited=got.cited, catalog=catalog,
                             current_year=year)
            if result is None or len(checked.accepted) > len(result.accepted):
                fetched, result = got, checked
            if len(result.accepted) >= MIN_LISTINGS:
                break
        fetched.input_tokens, fetched.output_tokens = in_tokens, out_tokens
    except Exception as e:                                  # one model failing must not stop the others
        _log.warning("Price fetch failed for %s %s: %s", brand, model, type(e).__name__)
        with session_scope() as db:
            repo.add_run(db, status="failed", error=f"{type(e).__name__}"[:200], **run)
            db.commit()
        return
    good = len(result.accepted) >= MIN_LISTINGS
    with session_scope() as db:
        row = repo.add_run(
            db, status="ok" if result.accepted else "no_listings", proposed=len(fetched.raw),
            verified=len(result.accepted), rejected=result.rejected, reject_reasons=json.dumps(dict(result.reasons)),
            sources_consulted=fetched.sources_consulted, input_tokens=fetched.input_tokens,
            output_tokens=fetched.output_tokens, **run)
        if result.accepted:
            repo.upsert_listings(db, row.id, brand, model, [vars(v) for v in result.accepted], _now())
        if good:
            repo.mark_unseen_inactive(db, brand, model, row.id)
        db.commit()
    _log.info("Price refresh %s %s: %d proposed, %d verified", brand, model, len(fetched.raw), len(result.accepted))

