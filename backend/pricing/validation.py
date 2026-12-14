"""
Verification of what the language model reports. The model is a reader, never an authority: every listing must
survive these checks, in code, before it can influence a price.

  * the page URL must be one the web search actually returned or cited (a made-up URL is dropped);
  * its host must be one of the three sources, and must match the source the model claimed;
  * the evidence snippet it quotes must contain the price it states;
  * it must be a NEW vehicle of the right brand and model, a plausible model year and a plausible price
    next to our own MSRP;
  * duplicates (the same vehicle shown twice) and statistical outliers are removed.
"""
from __future__ import annotations

import re
import statistics
from collections import Counter
from dataclasses import dataclass, field
from urllib.parse import parse_qsl, urlsplit

from backend.pricing.sources import domain_of, source_for_host

STATES = {
    "AL": "Alabama", "AK": "Alaska", "AZ": "Arizona", "AR": "Arkansas", "CA": "California", "CO": "Colorado",
    "CT": "Connecticut", "DE": "Delaware", "FL": "Florida", "GA": "Georgia", "HI": "Hawaii", "ID": "Idaho",
    "IL": "Illinois", "IN": "Indiana", "IA": "Iowa", "KS": "Kansas", "KY": "Kentucky", "LA": "Louisiana",
    "ME": "Maine", "MD": "Maryland", "MA": "Massachusetts", "MI": "Michigan", "MN": "Minnesota",
    "MS": "Mississippi", "MO": "Missouri", "MT": "Montana", "NE": "Nebraska", "NV": "Nevada",
    "NH": "New Hampshire", "NJ": "New Jersey", "NM": "New Mexico", "NY": "New York", "NC": "North Carolina",
    "ND": "North Dakota", "OH": "Ohio", "OK": "Oklahoma", "OR": "Oregon", "PA": "Pennsylvania",
    "RI": "Rhode Island", "SC": "South Carolina", "SD": "South Dakota", "TN": "Tennessee", "TX": "Texas",
    "UT": "Utah", "VT": "Vermont", "VA": "Virginia", "WA": "Washington", "WV": "West Virginia",
    "WI": "Wisconsin", "WY": "Wyoming", "DC": "District of Columbia",
}
_STATE_NAMES = {name.lower(): name for name in STATES.values()}

MIN_PRICE, MAX_PRICE = 8_000, 300_000
MSRP_LOW, MSRP_HIGH = 0.60, 1.40          # advertised new-car price as a share of our MSRP
MAX_NEW_MILEAGE = 500                      # delivery miles only
_ID_PARAMS = {"listingid", "listing", "id", "vin", "vehicleid", "inventoryid"}
_NOISE = re.compile(r"[^a-z0-9]+")


def norm(text: str | None) -> str:
    return _NOISE.sub("", (text or "").lower())


def listing_key(url: str) -> str:
    """Identity of a listing URL: host + path + the query/fragment parts that name the vehicle (not tracking)."""
    parts = urlsplit((url or "").strip())
    host = (parts.hostname or "").lower().removeprefix("www.")
    ids = sorted(f"{k.lower()}={v}" for k, v in parse_qsl(parts.query) if k.lower() in _ID_PARAMS)
    fragment = parts.fragment if "=" in parts.fragment else ""
    return "|".join([host, parts.path.rstrip("/").lower(), "&".join(ids), fragment.lower()])


def state_name(location: str | None, state: str | None) -> str | None:
    """US state (full name) from the model's state field or the tail of the listed location."""
    for candidate in (state, (location or "").rsplit(",", 1)[-1]):
        c = (candidate or "").strip()
        if c.upper() in STATES:
            return STATES[c.upper()]
        if c.lower() in _STATE_NAMES:
            return _STATE_NAMES[c.lower()]
    return None


def price_in_evidence(price: float, evidence: str | None) -> bool:
    """The quoted snippet must show the price: '$38,995', '38995' and '$38,995.00' all count."""
    if not evidence:
        return False
    text = evidence.replace(",", "").replace(" ", "")
    return str(int(round(price))) in text


def model_matches(target_model: str, listing_model: str | None, listing_trim: str | None,
                  catalog: frozenset[str]) -> bool:
    """
    Same nameplate. 'F-150' must not accept 'F-150 Lightning' when that is a different model we sell, and a
    'RAV4 Hybrid' target needs the word hybrid somewhere in the listing's model or trim.
    """
    target, model = norm(target_model), norm(listing_model)
    if not target or not model:
        return False
    if target == model:
        return True
    haystack = model + norm(listing_trim)
    wants_hybrid = "hybrid" in target
    if wants_hybrid:
        if "hybrid" not in haystack:
            return False
        base = target.replace("hybrid", "")
        return model == base or model.startswith(base) and model not in catalog
    if model.startswith(target):
        longer = [c for c in catalog if c != target and c.startswith(target) and model.startswith(c)]
        return model not in catalog and not longer
    return False


@dataclass
class Verified:
    source: str
    url: str
    brand: str
    model: str
    trim: str | None
    year: int | None
    price: float
    mileage: int | None
    dealer_name: str | None
    location: str | None
    region: str | None
    fingerprint: str = ""


@dataclass
class ValidationResult:
    accepted: list[Verified] = field(default_factory=list)
    reasons: Counter = field(default_factory=Counter)

    @property
    def rejected(self) -> int:
        return sum(self.reasons.values())


def verify(raw: list[dict], *, brand: str, model: str, msrp: float | None, cited: set[str],
           catalog: frozenset[str], current_year: int, open_sources: bool = False) -> ValidationResult:
    """`open_sources` accepts any dealer or aggregator site (the listing's own site becomes its source), not only the three named ones."""
    out = ValidationResult()
    seen: set[str] = set()
    for item in raw:
        reason = _reject_reason(item, brand=brand, model=model, msrp=msrp, cited=cited, catalog=catalog,
                                current_year=current_year, open_sources=open_sources)
        if reason:
            out.reasons[reason] += 1
            continue
        host = urlsplit(item["url"].strip()).hostname or ""
        source = source_for_host(host) or (domain_of(host) if open_sources else "")
        # A results page lists many vehicles, so the page is not the identity: the vehicle is. The same car shown
        # on two sites (same dealer, trim, year, price) counts once.
        car = "|".join([norm(item.get("dealer_name")) or listing_key(item["url"]), norm(item.get("trim")),
                        str(item.get("year")), str(round(float(item["price"])))])
        if car in seen:
            out.reasons["duplicate"] += 1
            continue
        seen.add(car)
        out.accepted.append(Verified(
            fingerprint=car, source=source, url=item["url"].strip(), brand=brand, model=model,
            trim=item.get("trim"), year=item.get("year"), price=float(item["price"]),
            mileage=item.get("mileage"), dealer_name=item.get("dealer_name"), location=item.get("location"),
            region=state_name(item.get("location"), item.get("state"))))
    _drop_outliers(out)
    return out


def _reject_reason(item: dict, *, brand, model, msrp, cited, catalog, current_year, open_sources=False) -> str | None:
    url = (item.get("url") or "").strip()
    host = urlsplit(url).hostname or ""
    source = source_for_host(host) or (domain_of(host) if open_sources else None)
    if not url or not source:
        return "not_a_listed_source"
    claimed = (item.get("source") or "").lower().removeprefix("www.")
    if claimed and not open_sources and source_for_host(claimed) != source:
        return "source_mismatch"
    if listing_key(url) not in cited:
        return "url_not_in_search_results"
    try:
        price = float(item.get("price"))
    except (TypeError, ValueError):
        return "no_price"
    if not MIN_PRICE <= price <= MAX_PRICE:
        return "implausible_price"
    if msrp and not MSRP_LOW <= price / msrp <= MSRP_HIGH:
        return "price_far_from_msrp"
    if not price_in_evidence(price, item.get("evidence")):
        return "price_not_in_evidence"
    if (item.get("condition") or "").lower() != "new":
        return "not_new"
    miles = item.get("mileage")
    if isinstance(miles, (int, float)) and miles > MAX_NEW_MILEAGE:
        return "not_new"
    if item.get("brand") and norm(item["brand"]) != norm(brand):     # the search is already per brand
        return "wrong_brand"
    if not model_matches(model, item.get("model"), item.get("trim"), catalog):
        return "wrong_model"
    year = item.get("year")
    if isinstance(year, int) and not current_year - 1 <= year <= current_year + 1:
        return "model_year_out_of_range"
    return None


def _drop_outliers(result: ValidationResult) -> None:
    """With enough listings, drop prices far outside the pack (median +/- 3.5 scaled MADs, at least 12% of median)."""
    prices = [v.price for v in result.accepted]
    if len(prices) < 6:
        return
    med = statistics.median(prices)
    mad = statistics.median(abs(p - med) for p in prices) * 1.4826
    limit = max(3.5 * mad, 0.12 * med)
    kept = [v for v in result.accepted if abs(v.price - med) <= limit]
    result.reasons["outlier"] += len(result.accepted) - len(kept)
    result.accepted = kept


def market_stats(prices: list[float], sources: int) -> dict:
    """Distribution of the verified asking prices, with a confidence label that says how far to trust it."""
    n = len(prices)
    if n == 0:
        return {"n": 0, "confidence": "none"}
    ordered = sorted(prices)
    q = statistics.quantiles(ordered, n=4, method="inclusive") if n >= 2 else [ordered[0]] * 3
    median = statistics.median(ordered)
    spread = (q[2] - q[0]) / median if median else 1.0
    if n >= 10 and sources >= 2 and spread < 0.12:
        confidence = "high"
    elif n >= 5 and spread < 0.20:
        confidence = "medium"
    elif n >= 3:
        confidence = "low"
    else:
        confidence = "none"
    return {"n": n, "median": median, "mean": statistics.fmean(ordered), "p25": q[0], "p75": q[2],
            "min": ordered[0], "max": ordered[-1], "spread_pct": spread * 100, "sources": sources,
            "confidence": confidence}
