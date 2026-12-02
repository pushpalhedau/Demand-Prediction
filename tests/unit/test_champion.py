import numpy as np
import pandas as pd
import pytest

from backend.ml import backtest as bt
from backend.ml import champion as ch


def _series(values, start="2015-01-01"):
    return pd.Series(values, index=pd.date_range(start, periods=len(values), freq="MS"), dtype=float)


def _seasonal(years=6, growth=1.0, noise=0.0, seed=0):
    base = np.array([80, 85, 110, 100, 105, 108, 95, 90, 102, 99, 88, 130], dtype=float)
    values = np.tile(base, years) * growth ** (np.arange(12 * years) / 12)
    if noise:
        values = values * (1 + np.random.default_rng(seed).normal(0, noise, len(values)))
    return _series(values)


BASELINES = ("seasonal_naive", "seasonal_drift")


def test_under_two_years_is_insufficient_and_has_no_champion():
    r = ch.select_champion(_seasonal(1))
    assert r.status == "insufficient_history" and r.champion is None
    assert ch.accuracy_statement(r)["status"] == "not_enough_history"


def test_between_two_and_three_years_uses_the_baseline_without_quoting_accuracy():
    r = ch.select_champion(_seasonal(3).iloc[:30])
    assert r.status == "baseline_only" and r.champion == ch.BASELINE
    assert ch.accuracy_statement(r)["status"] == "not_measured_yet"


def test_baseline_wins_ties():
    # perfectly repeating series: baseline and drift are both exact, so the simpler baseline must stay champion
    r = ch.select_champion(_seasonal(6), models=BASELINES)
    assert r.status == "measured" and r.champion == "seasonal_naive"


FAST = ("seasonal_naive", "seasonal_blend")


def test_the_preferred_average_is_used_when_the_baseline_does_not_clearly_win():
    s = _seasonal(8, growth=1.10)                       # steady growth: the blend follows it, plain naive lags
    r = ch.select_champion(s, models=FAST)
    assert r.champion == "seasonal_blend" and r.quarter_wape["seasonal_blend"] < r.quarter_wape["seasonal_naive"]


def test_the_baseline_takes_over_when_it_clearly_beats_the_preferred_model():
    s = _seasonal(8, noise=0.05, seed=2)               # noise only: the trend adjustment adds error, naive does not
    r = ch.select_champion(s, models=FAST, margin=0.0)
    assert r.quarter_wape["seasonal_naive"] < r.quarter_wape["seasonal_blend"]
    assert r.champion == "seasonal_naive"
    assert ch.select_champion(s, models=FAST, margin=1.0).champion == "seasonal_blend"   # margin can keep the preferred one


def test_preferred_model_is_the_strongest_average_available():
    assert ch.preferred_model(("seasonal_naive", "seasonal_blend", "blend_prophet")) == "blend_prophet"
    assert ch.preferred_model(("seasonal_naive", "seasonal_blend")) == "seasonal_blend"
    assert ch.preferred_model(("seasonal_naive", "seasonal_drift")) is None


def test_default_candidates_are_the_baseline_and_the_prophet_average():
    assert ch.CANDIDATES == ("seasonal_naive", "blend_prophet") and "prophet" not in "".join(ch.FAST_CANDIDATES)


def test_scores_come_from_history_the_model_could_see(monkeypatch):
    seen = []
    real = bt.forecast_with

    def spy(model, train, horizon):
        seen.append(train.index[-1])
        return real(model, train, horizon)

    monkeypatch.setattr(bt, "forecast_with", spy)
    s = _seasonal(5, noise=0.05)
    ch.select_champion(s, models=BASELINES)
    assert max(seen) < s.index[-1]            # no origin is the last month: nothing is scored on data it trained on


def test_accuracy_statement_reports_measured_values_only():
    s = _seasonal(7, noise=0.06, seed=3)
    r = ch.select_champion(s, models=BASELINES)
    a = ch.accuracy_statement(r)
    assert a["status"] == "measured" and a["scored_quarters"] >= ch.MIN_ORIGINS
    assert a["quarter_error_pct"] == pytest.approx(r.quarter_wape[r.champion] * 100, abs=0.05)
    assert a["baseline_quarter_error_pct"] == pytest.approx(r.quarter_wape[ch.BASELINE] * 100, abs=0.05)


def test_predict_returns_whole_future_months_with_a_calibrated_range():
    s = _seasonal(7, noise=0.06, seed=4)
    r = ch.select_champion(s, models=BASELINES)
    out = ch.predict(s, r, horizon=3)
    assert list(out.index) == list(pd.date_range(s.index[-1] + pd.offsets.MonthBegin(1), periods=3, freq="MS"))
    assert (out["low"] <= out["expected"]).all() and (out["expected"] <= out["high"]).all()


def test_range_is_missing_not_invented_when_it_cannot_be_calibrated():
    s = _seasonal(3).iloc[:30]
    r = ch.select_champion(s)            # baseline_only: no backtest, so no calibrated range
    out = ch.predict(s, r, horizon=3)
    assert out["low"].isna().all() and out["high"].isna().all()
    assert ch.quarter_range(out, r) is None


def test_range_widens_with_noisier_history():
    quiet, noisy = _seasonal(8, noise=0.02, seed=1), _seasonal(8, noise=0.15, seed=1)
    widths = []
    for s in (quiet, noisy):
        r = ch.select_champion(s, models=BASELINES)
        q = ch.quarter_range(ch.predict(s, r), r)
        widths.append((q["high"] - q["low"]) / q["expected"])
    assert widths[1] > widths[0] * 2


def test_the_range_holds_out_of_sample_about_as_often_as_claimed():
    # calibrate on the first part of a noisy series, then check the range on quarters it never saw
    s = _seasonal(14, noise=0.08, seed=7)
    fit, holdout = s.iloc[:96], s
    r = ch.select_champion(fit, models=("seasonal_naive",), level=0.80)
    lo, hi = r.quarter_factors
    results = bt.rolling_backtest(holdout, horizon=3, min_train=96, step=1, models=("seasonal_naive",))
    totals = ch._quarter_totals(results)
    held = ((totals["actual"] / totals["forecast"]).between(lo, hi)).mean()
    assert 0.65 <= held <= 0.95            # claimed 80%


def test_empty_or_all_nan_series_is_insufficient():
    assert ch.select_champion(_series([np.nan] * 40)).status == "insufficient_history"


def test_range_is_wider_than_calm_history_alone_would_give(monkeypatch):
    ratios = np.random.default_rng(5).normal(1.0, 0.05, 60)
    buffer = ch.STRESS_BUFFER
    lo, hi = ch._quantile_pair(ratios, 0.80)
    monkeypatch.setattr(ch, "STRESS_BUFFER", 1.0)
    lo1, hi1 = ch._quantile_pair(ratios, 0.80)
    assert np.log(hi / lo) == pytest.approx(np.log(hi1 / lo1) * buffer, rel=1e-6)


def test_one_shock_quarter_widens_the_range():
    calm = np.random.default_rng(6).normal(1.0, 0.04, 40)
    shocked = np.append(calm, 0.6)
    assert np.subtract(*ch._quantile_pair(shocked, 0.8)[::-1]) > np.subtract(*ch._quantile_pair(calm, 0.8)[::-1])


def test_stress_figure_is_at_least_the_typical_error_and_shown_with_it():
    s = _seasonal(8, noise=0.08, seed=9)
    r = ch.select_champion(s, models=BASELINES)
    a = ch.accuracy_statement(r)
    assert a["bad_quarter_error_pct"] >= a["quarter_error_pct"]
    assert "shock" in a["note"]


def test_stress_figure_catches_a_shock_that_the_typical_error_hides():
    base = _seasonal(8)
    shocked = base.copy()
    shocked.iloc[60:66] *= 0.5                      # a six-month collapse the baseline cannot foresee
    typical = ch.accuracy_statement(ch.select_champion(shocked, models=("seasonal_naive",)))
    assert typical["bad_quarter_error_pct"] > typical["quarter_error_pct"] * 2


def test_no_stress_figure_without_a_measured_status():
    assert "bad_quarter_error_pct" not in ch.accuracy_statement(ch.select_champion(_seasonal(1)))
