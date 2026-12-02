import numpy as np
import pandas as pd

from backend.ml import forecast_report as fr


def _monthly(years=6, noise=0.05, seed=0):
    base = np.array([80, 85, 110, 100, 105, 108, 95, 90, 102, 99, 88, 130], dtype=float)
    v = np.tile(base, years) * (1 + np.random.default_rng(seed).normal(0, noise, 12 * years))
    return pd.Series(v, index=pd.date_range("2018-01-01", periods=len(v), freq="MS"))


def test_block_has_measured_accuracy_forecast_and_comparison():
    s = _monthly()
    start = s.index[-1] + pd.offsets.MonthBegin(1)
    b = fr.champion_block(s, 3, current_expected=float(s.iloc[-12:-9].sum()), current_window_start=start)
    assert b["accuracy"]["status"] == "measured" and b["method"] in fr._REQUEST_MODELS
    assert len(b["forecast"]) == 3 and b["aligned"] is True
    assert b["total"]["low"] < b["total"]["expected"] < b["total"]["high"]
    assert b["vs_current"]["champion_expected"] == b["total"]["expected"]


def test_longer_horizons_have_no_invented_total_range():
    s = _monthly()
    b = fr.champion_block(s, 6, 600.0, s.index[-1] + pd.offsets.MonthBegin(1))
    assert len(b["forecast"]) == 6 and b["total"]["low"] is None


def test_short_history_says_so_instead_of_forecasting():
    s = _monthly(years=1)
    b = fr.champion_block(s, 3, 300.0, s.index[-1] + pd.offsets.MonthBegin(1))
    assert b["accuracy"]["status"] == "not_enough_history" and b["forecast"] == [] and b["total"] is None


def test_a_failure_in_the_extra_panel_never_breaks_the_report(monkeypatch):
    monkeypatch.setattr(fr.champ, "select_champion", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom")))
    b = fr.champion_block(_monthly(), 3, 300.0, pd.Timestamp("2024-01-01"))
    assert b["accuracy"]["status"] == "unavailable"


def _block(status="measured", low=1.0, high=3.0, aligned=True):
    return {"accuracy": {"status": status}, "aligned": aligned, "total": {"expected": 2.0, "low": low, "high": high}}


def test_champion_is_the_headline_only_where_it_is_validated():
    assert fr.use_champion_headline(3, False, _block()) is True
    assert fr.use_champion_headline(6, False, _block()) is False           # range only calibrated for the quarter
    assert fr.use_champion_headline(12, False, _block()) is False
    assert fr.use_champion_headline(3, True, _block()) is False            # what-if only exists for the current model
    assert fr.use_champion_headline(3, False, _block(status="not_measured_yet")) is False
    assert fr.use_champion_headline(3, False, _block(low=None, high=None)) is False
    assert fr.use_champion_headline(3, False, _block(aligned=False)) is False
    assert fr.use_champion_headline(3, False, {"accuracy": {"status": "unavailable"}, "total": None}) is False


class _Flags:
    def __init__(self, on):
        self.forecast_log = on


def _logged_block():
    return {"forecast": [{"x": "2026-09-01", "expected": 10.0, "low": 8.0, "high": 12.0}], "method": "seasonal_blend",
            "total": {"level_pct": 80}}


def test_forecast_tracking_switched_off_reports_off_and_never_writes(monkeypatch):
    import backend.repositories.forecast_log as repo

    monkeypatch.setattr(fr, "get_settings", lambda: _Flags(False))
    monkeypatch.setattr(repo, "record", lambda **k: (_ for _ in ()).throw(AssertionError("must not write")))
    assert fr._track_record(_logged_block(), "units_sold", _monthly(), scoped=True) == {"status": "off"}


def test_forecast_tracking_skips_filtered_views(monkeypatch):
    monkeypatch.setattr(fr, "get_settings", lambda: _Flags(True))
    assert fr._track_record(_logged_block(), "units_sold", _monthly(), scoped=False) is None


def test_a_missing_table_says_unavailable_instead_of_failing_or_pretending(monkeypatch):
    import backend.repositories.forecast_log as repo

    monkeypatch.setattr(fr, "get_settings", lambda: _Flags(True))
    monkeypatch.setattr(repo, "available", lambda: False)
    monkeypatch.setattr(repo, "record", lambda **k: (_ for _ in ()).throw(AssertionError("must not write")))
    assert fr._track_record(_logged_block(), "units_sold", _monthly(), scoped=True) == {"status": "unavailable"}


def test_a_storage_failure_never_breaks_the_report(monkeypatch):
    import backend.repositories.forecast_log as repo

    monkeypatch.setattr(fr, "get_settings", lambda: _Flags(True))
    monkeypatch.setattr(repo, "available", lambda: True)
    monkeypatch.setattr(repo, "record", lambda **k: (_ for _ in ()).throw(RuntimeError("disk full")))
    assert fr._track_record(_logged_block(), "units_sold", _monthly(), scoped=True) == {"status": "unavailable"}


def test_forecast_tracking_records_then_scores_then_summarises(monkeypatch):
    import backend.repositories.forecast_log as repo

    calls = []
    monkeypatch.setattr(fr, "get_settings", lambda: _Flags(True))
    monkeypatch.setattr(repo, "available", lambda: True)
    monkeypatch.setattr(repo, "record", lambda **k: calls.append(("record", k["origin_month"], k["rows"][0]["horizon"])) or 1)
    monkeypatch.setattr(repo, "score", lambda **k: calls.append(("score",)) or 0)
    monkeypatch.setattr(repo, "track", lambda **k: {"logged": 3, "scored": 0, "next_to_score": "2026-09-01"})
    monthly = _monthly()
    out = fr._track_record(_logged_block(), "units_sold", monthly, scoped=True)
    assert out == {"status": "on", "logged": 3, "scored": 0, "next_to_score": "2026-09-01"}
    assert calls == [("record", monthly.index[-1], 1), ("score",)]
