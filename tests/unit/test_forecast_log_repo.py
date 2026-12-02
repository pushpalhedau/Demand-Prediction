import pandas as pd

import backend.repositories.forecast_log as repo


class _Session:
    bind = object()

    def close(self):
        pass


def _reset():
    repo._AVAILABLE.update(at=0.0, ok=False)


def test_a_missing_table_is_reported_once_per_minute_not_per_call(monkeypatch):
    _reset()
    checks = []
    monkeypatch.setattr(repo, "get_db_session", lambda: _Session())
    monkeypatch.setattr(repo, "inspect", lambda bind: type("I", (), {"has_table": lambda self, name: checks.append(name) or False})())
    assert repo.available() is False and repo.available() is False and repo.available() is False
    assert checks == ["forecast_log"]                       # one catalogue lookup, then cached
    _reset()


def test_nothing_is_written_or_scored_when_the_table_is_missing(monkeypatch):
    _reset()
    repo._AVAILABLE.update(at=10**12, ok=False)             # cached "missing"
    monkeypatch.setattr(repo, "get_db_session", lambda: (_ for _ in ()).throw(AssertionError("must not open a session")))
    monthly = pd.Series([1.0], index=pd.to_datetime(["2026-08-01"]))
    assert repo.record(scope="group", target="units_sold", method="m", origin_month="2026-08-01", level_pct=80,
                       rows=[{"month": "2026-09-01", "horizon": 1, "expected": 1.0}]) == 0
    assert repo.score(scope="group", target="units_sold", booked_monthly=monthly) == 0
    _reset()


def test_a_failing_catalogue_lookup_means_not_available(monkeypatch):
    _reset()
    monkeypatch.setattr(repo, "get_db_session", lambda: _Session())
    monkeypatch.setattr(repo, "inspect", lambda bind: (_ for _ in ()).throw(RuntimeError("no connection")))
    assert repo.available() is False
    _reset()
