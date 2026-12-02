import numpy as np
import pandas as pd
import pytest

from backend.analytics import yoy_attribution as ya


def _split(rows):
    """A driver split as `driver_split` builds it: structural is what growing with the group (+5%) would have given each row."""
    out = []
    for name, base, cur, *rest in rows:
        kind = rest[0] if rest else "continuing"
        structural = base * 0.05
        total = cur - base
        specific = total - structural
        out.append({"name": name, "kind": kind, "base": base, "cur": cur, "total": total, "structural": structural,
                    "specific": specific, "sibling": rest[1] if len(rest) > 1 else np.nan, "brand": "Acme",
                    "own_dev_pct": specific / base * 100 if base else np.nan, "significant": False})
    return pd.DataFrame(out)


def test_the_furthest_behind_and_furthest_ahead_get_cards_in_money_order():
    split = _split([("A", 100, 70), ("B", 100, 90), ("C", 100, 95), ("D", 100, 140), ("E", 100, 120), ("F", 100, 106)])
    cards = ya.watch_cards(split)
    assert [(c["kind"], c["name"]) for c in cards] == [("behind", "A"), ("behind", "B"), ("behind", "C"), ("ahead", "D"), ("ahead", "E")]
    a = cards[0]
    assert a["total_pct"] == pytest.approx(-30.0) and a["gap"] == pytest.approx(-35.0) and a["own_dev_pct"] == pytest.approx(-35.0)
    assert round(a["group_pct"], 6) == 5.0                           # the group's pace the rows were built on


def test_entities_close_to_the_groups_pace_get_no_card():
    assert ya.watch_cards(_split([("A", 100, 104), ("B", 100, 106), ("C", 100, 107)])) == []


def test_new_and_closed_entities_never_get_a_card_and_do_not_move_the_group_pace():
    split = _split([("A", 100, 60), ("New", 0, 50, "new"), ("Gone", 80, 0, "gone")])
    cards = ya.watch_cards(split)
    assert [c["name"] for c in cards] == ["A"] and round(cards[0]["group_pct"], 6) == 5.0


def test_the_number_of_cards_is_capped_per_side():
    split = _split([(f"L{i}", 100, 60 + i) for i in range(6)] + [(f"W{i}", 100, 130 + i) for i in range(6)])
    cards = ya.watch_cards(split)
    assert sum(c["kind"] == "behind" for c in cards) == 3 and sum(c["kind"] == "ahead" for c in cards) == 2
    assert ya.watch_cards(split, behind=1, ahead=0) == [c for c in cards if c["name"] == "L0"]


def test_the_franchise_read_is_passed_through_and_missing_values_become_none():
    split = _split([("A", 100, 70, "continuing", -6.0), ("B", 100, 140)])
    a, b = ya.watch_cards(split)
    assert a["sibling_dev_pct"] == -6.0 and b["sibling_dev_pct"] is None and a["brand"] == "Acme"


def test_a_store_card_carries_its_dealer_id_so_it_can_link_to_the_store_page():
    split = _split([("A", 100, 60), ("B", 100, 140)])
    split["store_id"] = ["D1", None]
    a, b = ya.watch_cards(split)
    assert a["store_id"] == "D1" and b["store_id"] is None


def test_nothing_to_compare_gives_no_cards():
    assert ya.watch_cards(None) == [] and ya.watch_cards(pd.DataFrame()) == []
    assert ya.watch_cards(_split([("A", 100, 50, "gone")])) == []
