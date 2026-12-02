import pytest

from backend.tenancy.settings import InvalidSetting, validate_config


def test_ordinary_settings_pass():
    ok = validate_config({"currency": "GBP", "currency_symbol": "£", "language": "en",
                          "region_label": "County", "country_name": "United Kingdom", "news_gl": "GB"})
    assert ok["currency"] == "GBP" and ok["currency_symbol"] == "£"


@pytest.mark.parametrize("key,value", [
    ("currency_symbol", "<img src=x onerror=alert(1)>"),
    ("currency_symbol", "\"><script>"),
    ("region_label", "<b>State</b>"),
    ("region_label", "State\nLabel"),
    ("country_name", "Evil<script>"),
    ("currency", "usd"),
    ("language", "fr"),
    ("news_gl", "USA"),
])
def test_values_that_could_carry_markup_are_rejected(key, value):
    with pytest.raises(InvalidSetting):
        validate_config({key: value})


def test_keys_outside_the_whitelist_are_dropped_not_stored():
    assert validate_config({"status": "active", "name": "x", "currency": "EUR"}) == {"currency": "EUR"}


def test_stock_assumptions_accept_sensible_numbers_as_text_or_numbers():
    ok = validate_config({"floorplan_apr_pct": "6.5", "target_days_supply": 60, "gross_margin_pct": 9})
    assert ok == {"floorplan_apr_pct": "6.5", "target_days_supply": "60", "gross_margin_pct": "9"}


@pytest.mark.parametrize("key,value", [
    ("floorplan_apr_pct", "75"), ("floorplan_apr_pct", "0"), ("floorplan_apr_pct", "abc"), ("floorplan_apr_pct", "7.5%"),
    ("target_days_supply", "5"), ("target_days_supply", "999"), ("target_days_supply", "6.5"),
    ("gross_margin_pct", "-3"), ("gross_margin_pct", "50"),
])
def test_stock_assumptions_outside_a_sane_range_are_rejected(key, value):
    with pytest.raises(InvalidSetting):
        validate_config({key: value})


def test_assumptions_reach_the_tenant_profile_and_default_to_none():
    import uuid

    from backend.core.request_context import TenantProfile

    tid = uuid.uuid4()
    assert TenantProfile.from_config(tid, "x", {"currency": "EUR"}).assumptions is None
    p = TenantProfile.from_config(tid, "x", {"floorplan_apr_pct": "6.5", "target_days_supply": "60"})
    assert p.assumptions == {"floorplan_apr_pct": 6.5, "target_days_supply": 60.0}
