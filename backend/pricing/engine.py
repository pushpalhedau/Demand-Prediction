"""
The price suggestion. Pure arithmetic, no I/O, so it is easy to read and to test.

Rules, in order:
  * No suggestion unless the market read is trustworthy (>= 3 verified listings).
  * Aged or overstocked stock priced above the 25th-percentile market price -> price to the 25th percentile.
  * Above the market median -> come down to the median.
  * Well below the median on a fast-selling model -> room to raise towards the median.
  * Otherwise hold.
  * A gap beyond +/-15% is a mismatch (trim mix, wrong market), not a pricing signal: no move is suggested.
  * A raise is limited to +10% in one step.
  * Never below the margin floor: estimated cost (a share of MSRP, since no invoice is on file) plus a minimum margin.
"""
from __future__ import annotations

AGED_DAYS = 60
OVERSTOCK_SHARE = 0.25
FAST_DAYS_SUPPLY = 30
ABOVE_TOLERANCE = 0.02
BELOW_TOLERANCE = 0.03
MAX_PLAUSIBLE_GAP = 0.15      # beyond this the two prices are not for the same car mix
MAX_RAISE_STEP = 0.10


def _round10(x: float) -> float:
    return round(x / 10.0) * 10.0


def recommend(*, our_price: float | None, msrp: float | None, market: dict, days_in_stock: float | None,
              overstock_share: float | None, days_of_supply: float | None, est_cost_pct: float,
              min_margin_pct: float) -> dict:
    cost = msrp * est_cost_pct if msrp else None
    floor = cost * (1 + min_margin_pct) if cost else None
    base = {"est_cost": cost, "floor_price": floor}
    if not our_price or market.get("confidence") in (None, "none") or not market.get("median"):
        return {**base, "action": "insufficient", "reason": "no_market", "suggested_price": None}

    median, p25 = market["median"], market["p25"]
    gap_pct = (our_price - median) / median
    if abs(gap_pct) > MAX_PLAUSIBLE_GAP:
        return {**base, "action": "insufficient", "reason": "not_comparable", "suggested_price": None, "gap_pct": gap_pct * 100}
    aged = bool((days_in_stock or 0) >= AGED_DAYS or (overstock_share or 0) >= OVERSTOCK_SHARE)
    fast = days_of_supply is not None and days_of_supply < FAST_DAYS_SUPPLY

    if aged and our_price > p25:
        target, reason = p25, "clear_stock"
    elif gap_pct > ABOVE_TOLERANCE:
        target, reason = median, "above_market"
    elif gap_pct < -BELOW_TOLERANCE and fast:
        target, reason = median * 0.99, "room_to_raise"
    else:
        target, reason = our_price, "in_line"

    if target > our_price:
        target = min(target, our_price * (1 + MAX_RAISE_STEP))
    target = _round10(target)
    floor_limited = False
    if floor and target < floor and target < our_price:
        # The floor only ever limits a price CUT; it never pushes a price up. Round up so the price still clears it.
        target, floor_limited = min(our_price, _round10(floor + 5)), True
        reason = "floor_limited"

    change = target - our_price
    if abs(change) < 10:
        action = "hold"
    else:
        action = "lower" if change < 0 else "raise"
    if action == "hold":
        target, change = our_price, 0.0
        reason = "below_floor" if floor and our_price < floor else "in_line"
        floor_limited = False
    margin = (target - cost) / target * 100 if cost else None
    return {**base, "action": action, "reason": reason, "suggested_price": target, "change": change,
            "change_pct": change / our_price * 100, "gap_pct": gap_pct * 100, "est_margin_pct": margin,
            "floor_limited": floor_limited, "aged": aged}
