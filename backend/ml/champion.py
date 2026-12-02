"""
Per-account champion/challenger forecasting with honest ranges and a measured accuracy statement.

Why this exists (see docs/research/forecast-backtest-findings.md): on real market data a default Prophet fit loses to
"same month last year" in normal times, and Prophet's "95%" band holds the actual only ~65-74% of the time at 3-12
months. So for each account we:

1. backtest a small set of candidate models on THAT account's own monthly history (rolling origin, the model never
   sees past its origin, via `backend.ml.backtest`),
2. use the seasonal baseline unless a challenger beats it by a clear margin on next-quarter totals (what a dealer
   plans on),
3. build the range from the champion's own backtest errors, so a "80% range" is about an 80% range,
4. report the measured error, or say there is not enough history yet.

Pure functions over a month-start pandas Series: no database, no web framework. The caller (a service or the import
job) supplies the series and decides where to store the result.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from statistics import NormalDist

import numpy as np
import pandas as pd

from backend.ml import backtest as bt

# Evidence (docs/research/champion-backtest.md, public US series, scored on quarters no selection step saw): picking the
# backtest winner among models did NOT beat a fixed average; the average of the seasonal blend and Prophet was 20% better
# than the plain baseline and never worse in 12 of 12 cases. So the policy is "use the preferred average, and fall back to
# the plain baseline only if the baseline clearly wins on this account's own history".
CANDIDATES = ("seasonal_naive", "blend_prophet")
FAST_CANDIDATES = ("seasonal_naive", "seasonal_blend")     # no Prophet fits: for request time
BASELINE = bt.BASELINE
HORIZON = 3                  # the next quarter is the planning unit
MIN_MONTHS_BASELINE = 24     # two seasons: enough for "same month last year" and a year-on-year trend
MIN_MONTHS_MEASURED = 36     # enough for a few scored origins on top of a 24-month minimum training window
MIN_TRAIN = 24
MIN_ORIGINS = 6              # fewer scored quarters than this and we do not quote an error
MIN_SAMPLES_FOR_INTERVAL = 8
DEFAULT_MARGIN = 0.05        # the baseline replaces the preferred model only if it beats it by 5% (relative) on this account
DEFAULT_LEVEL = 0.80
# Ranges are widened by this factor over what calm-period errors alone imply. Chosen on public US vehicle series
# (4 series x 2 baseline models x 3 calibration cut-offs): a plain error-quantile range held 72% of the time for a
# claimed 80% (62% when the unseen years contained COVID and the chip shortage); sd x 1.25 held 84% (76% in that harsh
# case) and sd x 1.5 held 88% (82% in the harsh case) at a range about 20% wider. A full-pipeline check with
# Prophet, calibrated only on calm 2010-2018 and scored on 2019-2025, held 60-74% at x1.25, so we use x1.5. Calm
# history cannot show how bad a shock gets, so we buy the margin back explicitly.
STRESS_BUFFER = 1.5
BAD_QUARTER_PCTILE = 0.90    # "1 quarter in 10 was worse than this": the stress figure shown beside the typical error


@dataclass(frozen=True)
class ChampionResult:
    """What the backtest learned about one account's series."""
    status: str                                   # "measured" | "baseline_only" | "insufficient_history"
    champion: str | None
    quarter_wape: dict[str, float] = field(default_factory=dict)   # model -> next-quarter WAPE
    month_wape: dict[str, float] = field(default_factory=dict)     # model -> pooled monthly WAPE
    origins: int = 0                              # scored quarters
    months: int = 0                               # months of history used
    level: float = DEFAULT_LEVEL
    # champion's actual/forecast ratio quantiles, per horizon month and for the quarter total (None = not enough data)
    month_factors: dict[int, tuple[float, float]] = field(default_factory=dict)
    quarter_factors: tuple[float, float] | None = None
    bad_quarter_error: float | None = None        # 90th-percentile |error| of a quarter total over the backtest
    quarter_coverage: float | None = None         # in-sample hit rate of the quarter range (~level by construction; not out-of-sample proof)


def _quantile_pair(ratios: np.ndarray, level: float) -> tuple[float, float]:
    """
    Range for actual/forecast: centred on the typical log-error, half-width = z(level) x spread x STRESS_BUFFER.
    Spread-based rather than raw quantiles because quantiles of a few calm quarters cannot see the tail.
    """
    logs = np.log(np.clip(ratios, 1e-9, None))
    z = NormalDist().inv_cdf(0.5 + level / 2)
    centre, half = float(np.median(logs)), z * float(logs.std(ddof=1)) * STRESS_BUFFER
    return float(np.exp(centre - half)), float(np.exp(centre + half))


def _month_factors(rows: pd.DataFrame, level: float, horizon: int) -> dict[int, tuple[float, float]]:
    """Ratio quantiles per horizon month. Neighbouring horizons are pooled so each estimate has enough samples."""
    rows = rows[rows["forecast"] > 0].assign(ratio=lambda d: d["actual"] / d["forecast"])
    out = {}
    for h in range(1, horizon + 1):
        pool = rows[(rows["horizon"] >= h - 1) & (rows["horizon"] <= h + 1)]["ratio"].to_numpy()
        if len(pool) < MIN_SAMPLES_FOR_INTERVAL:
            pool = rows["ratio"].to_numpy()
        if len(pool) >= MIN_SAMPLES_FOR_INTERVAL:
            out[h] = _quantile_pair(pool, level)
    return out


def _quarter_totals(rows: pd.DataFrame) -> pd.DataFrame:
    q = rows[rows["horizon"] <= HORIZON]
    full = q.groupby("origin").filter(lambda g: len(g) == HORIZON)
    return full.groupby("origin")[["actual", "forecast"]].sum().reset_index()


def _quarter_factors(rows: pd.DataFrame, level: float) -> tuple[tuple[float, float] | None, float | None]:
    totals = _quarter_totals(rows)
    totals = totals[totals["forecast"] > 0]
    if len(totals) < MIN_SAMPLES_FOR_INTERVAL:
        return None, None
    ratios = (totals["actual"] / totals["forecast"]).to_numpy()
    lo, hi = _quantile_pair(ratios, level)
    coverage = float(((ratios >= lo) & (ratios <= hi)).mean())
    return (lo, hi), coverage


def _bad_quarter_error(rows: pd.DataFrame) -> float | None:
    totals = _quarter_totals(rows)
    totals = totals[totals["actual"] > 0]
    if len(totals) < MIN_SAMPLES_FOR_INTERVAL:
        return None
    pct = ((totals["forecast"] - totals["actual"]).abs() / totals["actual"]).to_numpy()
    return float(np.quantile(pct, BAD_QUARTER_PCTILE))


def preferred_model(models: tuple[str, ...]) -> str | None:
    """The model used unless the baseline clearly beats it: the strongest averaged forecast available in `models`."""
    for name in ("blend_prophet", "seasonal_blend"):
        if name in models:
            return name
    return None


def select_champion(series: pd.Series, *, models: tuple[str, ...] = CANDIDATES, level: float = DEFAULT_LEVEL,
                    margin: float = DEFAULT_MARGIN, step: int = 1, min_train: int = MIN_TRAIN) -> ChampionResult:
    """
    Backtest `models` on one monthly series. The preferred averaged model is the champion, unless the plain baseline beats
    it by `margin` on this account's own history, in which case the baseline is (an automatic safety net).
    """
    series = series.dropna().sort_index()
    months = len(series)
    if months < MIN_MONTHS_BASELINE:
        return ChampionResult(status="insufficient_history", champion=None, months=months, level=level)
    if months < MIN_MONTHS_MEASURED:
        return ChampionResult(status="baseline_only", champion=BASELINE, months=months, level=level)
    if BASELINE not in models:
        models = (BASELINE, *models)
    preferred = preferred_model(models)

    results = bt.rolling_backtest(series, horizon=HORIZON, min_train=min_train, step=step, models=models)
    quarter = bt.quarter_errors(results).set_index("model")
    if quarter.empty or int(quarter["n"].min()) < MIN_ORIGINS:
        return ChampionResult(status="baseline_only", champion=BASELINE, months=months, level=level)

    quarter_wape = {m: float(quarter.loc[m, "wape"]) for m in quarter.index}
    month = bt.summarize(results.assign(horizon=1), by="horizon").set_index("model")      # pooled over horizons
    month_wape = {m: float(month.loc[m, "wape"]) for m in month.index}

    if preferred is None or quarter_wape[BASELINE] < quarter_wape[preferred] * (1 - margin):
        champion = BASELINE
    else:
        champion = preferred

    rows = results[results["model"] == champion]
    quarter_factors, coverage = _quarter_factors(rows, level)
    return ChampionResult(status="measured", champion=champion, quarter_wape=quarter_wape, month_wape=month_wape,
                          origins=int(quarter.loc[champion, "n"]), months=months, level=level,
                          month_factors=_month_factors(rows, level, HORIZON), quarter_factors=quarter_factors,
                          bad_quarter_error=_bad_quarter_error(rows), quarter_coverage=coverage)


def predict(series: pd.Series, result: ChampionResult, horizon: int = HORIZON) -> pd.DataFrame:
    """
    Forecast the next `horizon` months with the champion. Columns: expected, low, high (low/high are NaN when the
    account has too little history to calibrate a range, rather than a made-up band).
    """
    series = series.dropna().sort_index()
    if result.champion is None:
        raise ValueError("not enough history to forecast")
    fc, _, _ = bt.forecast_with(result.champion, series, horizon)
    fc = np.clip(fc, 0, None)
    index = pd.date_range(series.index[-1] + pd.offsets.MonthBegin(1), periods=horizon, freq="MS")
    low, high = np.full(horizon, np.nan), np.full(horizon, np.nan)
    for i in range(horizon):
        factors = result.month_factors.get(min(i + 1, max(result.month_factors, default=0)))
        if factors:
            low[i], high[i] = fc[i] * factors[0], fc[i] * factors[1]
    return pd.DataFrame({"expected": fc, "low": low, "high": high}, index=index)


def quarter_range(forecast: pd.DataFrame, result: ChampionResult) -> dict | None:
    """Range for the next-3-months total, calibrated on quarter totals (not by adding monthly bounds, which overstates it)."""
    if result.quarter_factors is None or len(forecast) < HORIZON:
        return None
    expected = float(forecast["expected"].iloc[:HORIZON].sum())
    return {"expected": expected, "low": expected * result.quarter_factors[0], "high": expected * result.quarter_factors[1],
            "level_pct": int(round(result.level * 100))}


def accuracy_statement(result: ChampionResult) -> dict:
    """
    The measured-accuracy block for the screen. Never a number we did not measure: with too little history the status
    says so. `quarter_error_pct` is WAPE on next-quarter totals from the account's own history; `bad_quarter_error_pct`
    is the error that 1 quarter in 10 exceeded, the stress figure to show beside it.
    """
    if result.status == "insufficient_history":
        return {"status": "not_enough_history", "months": result.months, "needed_months": MIN_MONTHS_BASELINE}
    if result.status == "baseline_only":
        return {"status": "not_measured_yet", "method": BASELINE, "months": result.months,
                "needed_months": MIN_MONTHS_MEASURED,
                "note": "Using last year's same month until there is enough history to measure accuracy."}
    return {
        "status": "measured",
        "method": result.champion,
        "quarter_error_pct": round(result.quarter_wape[result.champion] * 100, 1),
        "bad_quarter_error_pct": None if result.bad_quarter_error is None else round(result.bad_quarter_error * 100, 1),
        "note": "Typical error is measured on this account's own history. In a shock (new tariffs, supply crisis, "
                "recession) errors have run 2-3x higher, which is why the range is wider than the typical error implies.",
        "baseline_quarter_error_pct": round(result.quarter_wape[BASELINE] * 100, 1),
        "scored_quarters": result.origins,
        "months": result.months,
        "range_level_pct": int(round(result.level * 100)),
    }
