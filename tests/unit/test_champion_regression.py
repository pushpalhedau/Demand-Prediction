"""
Guardrail on REAL data (the public US FRED snapshots in data/public): whatever the forecasting code becomes, the default
champion must keep beating plain "same month last year" on quarters it never saw, and its range must keep holding.

Baselines-only (fast, no Prophet). Method: fit the champion on history before a cutoff, then score it on every later
quarter. See docs/research/champion-backtest.md for the full study these thresholds come from.
"""
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from backend.ml import backtest as bt
from backend.ml import champion as ch

DATA = Path(__file__).resolve().parents[2] / "data" / "public"
SERIES = ["TOTALNSA", "LAUTONSA", "LTRUCKNSA", "MRTSSM44112USN"]
CUTS = ["2012-01-01", "2015-01-01", "2018-01-01"]
MODELS = ("seasonal_naive", "seasonal_blend")


def _load(series_id: str) -> pd.Series:
    path = DATA / f"{series_id}.csv"
    if not path.exists():
        pytest.skip(f"{path.name} not available")
    df = pd.read_csv(path)
    s = pd.Series(pd.to_numeric(df.iloc[:, 1], errors="coerce").to_numpy(), index=pd.to_datetime(df.iloc[:, 0])).dropna()
    return s["2000-01-01":"2025-12-01"]


@pytest.fixture(scope="module")
def outcomes():
    rows = []
    for sid in SERIES:
        s = _load(sid)
        for cut in CUTS:
            fit = s[: pd.Timestamp(cut) - pd.offsets.MonthBegin(1)]
            result = ch.select_champion(fit, models=MODELS, level=0.80)
            lo, hi = result.quarter_factors
            scored = bt.rolling_backtest(s, horizon=3, min_train=len(fit), step=1, models=tuple({"seasonal_naive", result.champion}))
            wape = {}
            for model, g in scored.groupby("model"):
                t = ch._quarter_totals(g)
                wape[model] = float((t["actual"] - t["forecast"]).abs().sum() / t["actual"].sum())
            t = ch._quarter_totals(scored[scored["model"] == result.champion])
            rows.append({"series": sid, "cut": cut, "champion": result.champion, "champion_wape": wape[result.champion],
                         "naive_wape": wape["seasonal_naive"], "held": float((t["actual"] / t["forecast"]).between(lo, hi).mean())})
    return pd.DataFrame(rows)


def test_champion_beats_the_plain_baseline_on_unseen_quarters_on_average(outcomes):
    assert outcomes["champion_wape"].mean() <= outcomes["naive_wape"].mean() * 0.97, outcomes.round(3).to_string()


def test_champion_is_rarely_much_worse_than_the_baseline(outcomes):
    worse = outcomes[outcomes["champion_wape"] > outcomes["naive_wape"] * 1.10]
    assert len(worse) <= 1, worse.round(3).to_string()


def test_claimed_80_percent_range_holds_between_65_and_95_percent_of_unseen_quarters(outcomes):
    assert 0.65 <= outcomes["held"].mean() <= 0.95, outcomes.round(3).to_string()
    assert outcomes["held"].min() >= 0.55, outcomes.round(3).to_string()


def test_blend_is_the_average_of_naive_and_drift():
    s = _load("TOTALNSA").iloc[:120]
    naive, drift, blend = (bt.forecast_with(m, s, 6)[0] for m in ("seasonal_naive", "seasonal_drift", "seasonal_blend"))
    assert np.allclose(blend, (naive + drift) / 2)


def test_blend_prophet_is_the_average_of_the_seasonal_blend_and_recent_prophet():
    s = _load("TOTALNSA").iloc[:100]
    ensemble = bt.forecast_with("blend_prophet", s, 3)[0]
    blend = bt.forecast_with("seasonal_blend", s, 3)[0]
    prophet = bt.forecast_with("prophet_recent", s, 3)[0]
    assert np.allclose(ensemble, (blend + prophet) / 2, rtol=0.02)     # Prophet is re-fitted, so allow a hair of Stan noise
