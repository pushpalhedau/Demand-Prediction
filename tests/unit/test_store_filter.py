import pandas as pd
from sqlalchemy.orm import Query

from backend.db.models import Dealer, Inventory, Sale
from backend.repositories import _filters as f
from backend.services import projection, stores


def _sql(query) -> str:
    return str(query.statement.compile(compile_kwargs={"literal_binds": True}))


def test_the_store_filter_narrows_sales_inventory_and_dealer_queries_to_that_dealer():
    scope = {"store": "D7"}
    assert "sales.dealer_id = 'D7'" in _sql(f.apply_sale_filters(Query(Sale.sale_id), scope))
    assert "inventory.dealer_id = 'D7'" in _sql(f.apply_inventory_filters(Query(Inventory.inventory_id), scope))
    assert "dealers.dealer_id = 'D7'" in _sql(f.apply_dealer_scope(Query(Dealer.dealer_id), scope))


def test_no_store_filter_adds_no_dealer_predicate():
    for none in ({}, {"store": None}, {"store": ""}):
        assert "dealer_id" not in _sql(f.apply_sale_filters(Query(Sale.sale_id), none))
        assert "dealer_id" not in _sql(f.apply_inventory_filters(Query(Inventory.inventory_id), none))


def test_a_single_store_is_never_treated_as_the_whole_group_for_the_forecast():
    assert projection.is_group_scope({"region": None}) is True
    assert projection.is_group_scope({"store": "D7"}) is False


def test_rank_is_highest_first_ties_share_a_place_and_missing_values_have_none():
    ids = pd.Series(["a", "b", "c", "d"])
    values = pd.Series([10.0, 30.0, 30.0, None])
    assert stores._rank(values, ids == "b") == 1 and stores._rank(values, ids == "c") == 1
    assert stores._rank(values, ids == "a") == 3
    assert stores._rank(values, ids == "d") is None
