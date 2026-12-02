"""
The play sentence catalog: complete (every scenario has English and German), consistent (same numbers in both languages),
used (nothing dead, nothing missing) and wired (the real generators produce catalog sentences in either language).
"""
import re
import string
import uuid
from pathlib import Path

import pandas as pd
import pytest

from backend.analytics import decision_engine as engine
from backend.analytics import play_text as pt
from backend.core.request_context import TenantProfile, bind_request, clear_request

ROOT = Path(__file__).resolve().parents[2]
ENGINE_SOURCE = (ROOT / "backend" / "analytics" / "decision_engine.py").read_text(encoding="utf-8")
TEXT_SOURCE = (ROOT / "backend" / "analytics" / "play_text.py").read_text(encoding="utf-8")


def _placeholders(template: str) -> set[str]:
    return {name for _, name, _, _ in string.Formatter().parse(template) if name}


@pytest.fixture
def language():
    def use(lang: str):
        bind_request(TenantProfile(tenant_id=uuid.uuid4(), language=lang), lang)

    yield use
    clear_request()


# ── the catalog itself ───────────────────────────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("key", sorted(pt.CATALOG))
def test_every_play_has_all_four_sentences_in_both_languages_with_the_same_numbers(key):
    entry = pt.CATALOG[key]
    assert set(entry) == {"en", "de"}
    for lang in ("en", "de"):
        assert set(entry[lang]) == set(pt.PARTS)
        assert all(entry[lang][part].strip() for part in pt.PARTS)
    for part in pt.PARTS:
        assert _placeholders(entry["en"][part]) == _placeholders(entry["de"][part]), f"{key}.{part}: placeholders differ"


@pytest.mark.parametrize("key", sorted(pt.CATALOG))
def test_german_is_actually_translated_not_copied(key):
    for part in pt.PARTS:
        assert pt.CATALOG[key]["de"][part] != pt.CATALOG[key]["en"][part], part


@pytest.mark.parametrize("lang", ["en", "de"])
@pytest.mark.parametrize("key", sorted(pt.CATALOG))
def test_every_play_renders_completely_in_each_language(language, key, lang):
    language(lang)
    values = {name: "X" for part in pt.PARTS for name in _placeholders(pt.CATALOG[key]["en"][part])}
    text = pt.render(key, **values)
    assert set(text) == set(pt.PARTS)
    assert all("{" not in v and "}" not in v for v in text.values())


def test_a_missing_value_or_unknown_scenario_fails_loudly_rather_than_printing_a_blank():
    with pytest.raises(KeyError):
        pt.render("allocation.transfer", movable="3")           # the other numbers were forgotten
    with pytest.raises(KeyError):
        pt.render("no.such.scenario")
    with pytest.raises(KeyError):
        pt.horizon("whenever")
    with pytest.raises(KeyError):
        pt.note("note.nonsense")


def test_every_play_has_a_direction_and_none_is_left_over():
    assert set(pt.DIRECTION) == set(pt.CATALOG)
    assert set(pt.DIRECTION.values()) <= {"out", "missing", "unlock"}
    assert set(pt.DIRECTION.values()) == {"out", "missing", "unlock"}        # all three kinds actually occur


@pytest.mark.parametrize("key", sorted(pt.CATALOG))
def test_the_money_sentence_always_states_the_amount_and_the_why_never_repeats_it(key):
    for lang in ("en", "de"):
        entry = pt.CATALOG[key][lang]
        assert "{amount}" in entry["money"], f"{key} [{lang}]: the money sentence must say how much"
        assert "{amount}" not in entry["why"], f"{key} [{lang}]: the why explains; the money sentence carries the amount"


@pytest.mark.parametrize("table", ["HORIZONS", "NOTES"])
def test_horizons_and_notes_exist_in_both_languages(table):
    for key, entry in getattr(pt, table).items():
        assert set(entry) == {"en", "de"} and entry["en"].strip() and entry["de"].strip(), key
        assert entry["en"] != entry["de"], key


def test_notes_carry_no_placeholders_because_they_state_a_fixed_fact():
    for key, entry in pt.NOTES.items():
        assert not _placeholders(entry["en"]) and not _placeholders(entry["de"]), key


# ── every sentence is used, and the code only asks for sentences that exist ──────────────────────────────────────
def _quoted(source: str, pattern: str) -> set[str]:
    return set(re.findall(pattern, source))


def test_every_play_scenario_in_the_catalog_is_used_by_the_engine():
    used = _quoted(ENGINE_SOURCE, r'"((?:allocation|targets|margin|inventory|fni|velocity|demand)\.[a-z_]+)"')
    assert used == set(pt.CATALOG), f"dead: {set(pt.CATALOG) - used}; missing: {used - set(pt.CATALOG)}"


def test_every_horizon_the_engine_asks_for_exists_and_none_is_unused():
    used = _quoted(ENGINE_SOURCE, r'pt\.horizon\("([a-z_0-9]+)"\)')
    assert used <= set(pt.HORIZONS), used - set(pt.HORIZONS)
    assert set(pt.HORIZONS) <= used, f"dead horizons: {set(pt.HORIZONS) - used}"


def test_every_note_is_reachable_and_none_is_unknown():
    body = TEXT_SOURCE[TEXT_SOURCE.index("def coverage_notes"):]
    used = _quoted(body, r'"(note\.[a-z_]+)"')
    assert used == set(pt.NOTES), f"dead: {set(pt.NOTES) - used}; unknown: {used - set(pt.NOTES)}"


# ── notes: what could not be checked, and never a silent blank ───────────────────────────────────────────────────
def _scorecard(n=8, targets=True, days=20.0, units=300):
    return pd.DataFrame({"dealer_name": [f"S{i}" for i in range(n)], "units_sold": [units] * n,
                         "annual_target_units": [400.0 if targets else 0.0] * n, "avg_days_to_close": [days] * n})


def test_a_healthy_account_with_no_plays_says_nothing_stands_out():
    keys = pt.coverage_notes(has_stock=True, scorecard=_scorecard(), history_months=36, plays_found=0)
    assert keys == ["note.nothing_stands_out"]


def test_nothing_is_said_about_a_problem_when_plays_were_found_and_every_check_ran():
    assert pt.coverage_notes(has_stock=True, scorecard=_scorecard(), history_months=36, plays_found=3) == []


def test_every_skipped_check_is_named():
    keys = pt.coverage_notes(has_stock=False, scorecard=_scorecard(n=1, targets=False), history_months=6, plays_found=0)
    assert keys == ["note.no_inventory", "note.no_targets", "note.single_store", "note.short_history", "note.nothing_in_checks_run"]


def test_nothing_in_the_checks_run_is_not_confused_with_nothing_stands_out():
    keys = pt.coverage_notes(has_stock=False, scorecard=_scorecard(), history_months=36, plays_found=0)
    assert "note.nothing_stands_out" not in keys and keys[-1] == "note.nothing_in_checks_run"


def test_a_few_stores_means_the_closing_speed_check_is_skipped():
    keys = pt.coverage_notes(has_stock=True, scorecard=_scorecard(n=4), history_months=36, plays_found=1)
    assert keys == ["note.few_stores"]


def test_an_empty_scorecard_or_missing_columns_never_crash():
    assert "note.single_store" in pt.coverage_notes(has_stock=True, scorecard=pd.DataFrame(), history_months=36, plays_found=1)
    bare = pd.DataFrame({"dealer_name": ["A", "B", "C"]})
    keys = pt.coverage_notes(has_stock=True, scorecard=bare, history_months=36, plays_found=1)
    assert "note.no_targets" in keys and "note.few_stores" in keys


def test_the_history_boundary_is_fourteen_months():
    assert "note.short_history" in pt.coverage_notes(has_stock=True, scorecard=_scorecard(), history_months=13, plays_found=1)
    assert "note.short_history" not in pt.coverage_notes(has_stock=True, scorecard=_scorecard(), history_months=14, plays_found=1)


# ── the real generators use the catalog, in either language ──────────────────────────────────────────────────────
BENCH = engine.Bench(gross_per_unit=2000.0, fni_per_deal=800.0, noise_floor=1000.0)


def _stock(rows):
    return pd.DataFrame(rows)


def test_allocation_picks_the_tight_wording_only_when_the_short_store_could_run_out(language):
    language("en")
    rows = [{"dealer_name": "Big", "vehicle_category": "SUV", "current_stock": 200, "demand_forecast_30d": 30},
            {"dealer_name": "Tiny", "vehicle_category": "SUV", "current_stock": 5, "demand_forecast_30d": 30}]
    tight = engine._play_allocation(_stock(rows), BENCH)[0]
    assert tight.scenario == "allocation.transfer_tight" and "could run out" in tight.detail
    assert tight.title == "Move about 40 suv cars to Tiny" and tight.horizon == "next 60 days"
    assert tight.direction == "unlock" and "of profit over the next 60 days" in tight.money and "48" in tight.money
    assert tight.why.startswith("Tiny has only about 5 days of suv stock left")
    rows[1]["current_stock"] = 25
    loose = engine._play_allocation(_stock(rows), BENCH)[0]
    assert loose.scenario == "allocation.transfer" and "could run out" not in loose.detail


def test_the_same_play_comes_out_in_german_with_german_numbers_and_horizon(language):
    language("de")
    rows = [{"dealer_name": "Big", "vehicle_category": "SUV", "current_stock": 200, "demand_forecast_30d": 30},
            {"dealer_name": "Tiny", "vehicle_category": "SUV", "current_stock": 5, "demand_forecast_30d": 30}]
    play = engine._play_allocation(_stock(rows), BENCH)[0]
    assert play.title == "Etwa 40 suv-Fahrzeuge zu Tiny verlagern" and play.horizon == "nächste 60 Tage"
    assert "könnte leer laufen" in play.detail and "Reichweite" in play.detail


def test_aged_stock_play_is_rendered_from_the_catalog_in_both_languages(language):
    snap = _stock([{"dealer_name": "Köln", "days_in_stock": 120, "current_stock": 25, "inventory_value_amt": 900_000.0,
                    "estimated_holding_cost": 12_000.0}])
    language("en")
    en = engine._play_aged_inventory(snap)[0]
    language("de")
    de = engine._play_aged_inventory(snap)[0]
    assert en.scenario == de.scenario == "inventory.aged"
    assert "tied up in slow-moving stock at Köln" in en.title and "gebunden in langsam drehendem Bestand bei Köln" in de.title
    assert en.horizon == "next 90 days" and de.horizon == "nächste 90 Tage"
    assert en.direction == de.direction == "out"
    assert "of profit is at risk over the next 90 days" in en.money and "gefährdet" in de.money


def _speed_scorecard(slowest_days, stores=6, others=20):
    days = [others] * (stores - 1) + [slowest_days]
    return pd.DataFrame({"dealer_name": [f"S{i}" for i in range(stores)], "units_sold": [300] * stores, "ttm_units": [300] * stores,
                         "avg_days_to_close": days})


def test_closing_speed_play_is_worded_as_a_possible_cost_and_states_its_assumption(language):
    language("en")
    play = engine._play_velocity(_speed_scorecard(28), BENCH)[0]          # 8 days slower: under the ceiling
    assert play.scenario == "velocity.slow_close" and play.title == "Sales at S5 take 8 days longer to close than elsewhere"
    assert play.direction == "missing" and play.confidence == "Low"
    assert play.money.startswith("Could be costing about ") and "S5" in play.money and "is lost" not in play.money
    assert "assumes each extra day costs about 1.7% of sales, up to 15%" in play.why
    assert "not measured from lost enquiries" in play.why and "an assumption" in play.detail


def test_the_assumption_quoted_in_the_text_is_the_one_the_code_uses(language):
    language("en")
    play = engine._play_velocity(_speed_scorecard(28), BENCH)[0]
    per_day = f"{100 / engine.VELOCITY_DAYS_PER_FULL_LOSS:.1f}%"
    cap = f"{engine.VELOCITY_MAX_SHARE * 100:.0f}%"
    assert per_day in play.why and cap in play.why


def test_the_hedged_closing_speed_play_reads_correctly_in_german(language):
    language("de")
    play = engine._play_velocity(_speed_scorecard(28), BENCH)[0]
    assert play.money.startswith("Könnte etwa ") and "S5" in play.money
    assert "1,7%" in play.why and "nicht an verlorenen Anfragen gemessen" in play.why


def test_when_the_assumption_hits_its_ceiling_no_money_figure_is_shown_and_a_note_says_why(language):
    language("en")
    sc = _speed_scorecard(40)                                              # 20 days slower: 33% of sales, past the 15% ceiling
    assert engine._play_velocity(sc, BENCH) == []
    assert engine.velocity_withheld(sc) is True
    keys = pt.coverage_notes(has_stock=True, scorecard=_scorecard(), history_months=36, plays_found=1, velocity_withheld=True)
    assert keys == ["note.velocity_withheld"]
    assert "no amount is shown" in pt.note("note.velocity_withheld")


def test_the_ceiling_boundary_is_exactly_fifteen_percent(language):
    language("en")
    at_ceiling = _speed_scorecard(29)                                       # 9 days: 9/60 = 15%
    just_over = _speed_scorecard(29.5)                                      # 9.5 days: 15.8%
    assert len(engine._play_velocity(at_ceiling, BENCH)) == 1 and engine.velocity_withheld(at_ceiling) is False
    assert engine._play_velocity(just_over, BENCH) == [] and engine.velocity_withheld(just_over) is True


def test_a_small_gap_or_too_few_stores_neither_shows_a_play_nor_a_withheld_note(language):
    language("en")
    small = _speed_scorecard(24)                                            # 4 days: under the 6-day threshold
    few = _speed_scorecard(40, stores=4)                                    # not enough comparable stores
    for sc in (small, few):
        assert engine._play_velocity(sc, BENCH) == [] and engine.velocity_withheld(sc) is False


def test_every_play_the_engine_can_make_carries_a_scenario_that_exists_in_the_catalog(language):
    language("en")
    plays = engine._play_allocation(_stock([
        {"dealer_name": "Big", "vehicle_category": "SUV", "current_stock": 200, "demand_forecast_30d": 30},
        {"dealer_name": "Tiny", "vehicle_category": "SUV", "current_stock": 5, "demand_forecast_30d": 30}]), BENCH)
    plays += engine._play_aged_inventory(_stock([{"dealer_name": "A", "days_in_stock": 120, "current_stock": 25,
                                                  "inventory_value_amt": 900_000.0, "estimated_holding_cost": 12_000.0}]))
    assert plays and all(p.scenario in pt.CATALOG for p in plays)


def test_every_play_the_engine_makes_carries_direction_money_and_why(language):
    language("en")
    plays = engine._play_allocation(_stock([
        {"dealer_name": "Big", "vehicle_category": "SUV", "current_stock": 200, "demand_forecast_30d": 30},
        {"dealer_name": "Tiny", "vehicle_category": "SUV", "current_stock": 5, "demand_forecast_30d": 30}]), BENCH)
    plays += engine._play_aged_inventory(_stock([{"dealer_name": "A", "days_in_stock": 120, "current_stock": 25,
                                                  "inventory_value_amt": 900_000.0, "estimated_holding_cost": 12_000.0}]))
    for p in plays:
        assert p.direction == pt.DIRECTION[p.scenario] and p.money.strip() and p.why.strip()
