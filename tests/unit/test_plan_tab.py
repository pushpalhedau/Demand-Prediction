from backend.api.routers.workspace import TABS
from backend.tenancy.capabilities import tab_available


def test_the_plan_is_the_first_tab_and_needs_only_sales():
    assert TABS[0] == "tab.plan"
    assert tab_available("tab.plan", {"sales": True}) is True
    assert tab_available("tab.plan", {"sales": False, "inventory": True}) is False


def test_every_listed_tab_has_a_data_requirement_rule():
    from backend.tenancy.capabilities import TAB_REQUIRES

    assert set(TABS) <= set(TAB_REQUIRES)


def test_an_account_without_stock_data_still_gets_the_plan_but_not_the_inventory_tab():
    caps = {"sales": True, "dealers": True, "customers": True, "inventory": False}
    assert tab_available("tab.plan", caps) and not tab_available("tab.inventory", caps)
