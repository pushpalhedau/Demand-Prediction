import re

from backend.analytics.stock_plan import RANGES as _STOCK_RANGES
from backend.core.errors import InvalidSetting
from backend.db.rls import TENANT_CONFIG_KEYS

# A tenant admin can edit these, and some end up in HTML. Anything outside these shapes is rejected,
# not escaped: it keeps stored-XSS out of every place a value might later be rendered.
_RULES = {
    "currency": re.compile(r"^[A-Z]{3}$"),
    "currency_symbol": re.compile(r"^[^<>&\"'`\\\x00-\x1f]{1,4}$"),
    "symbol_position": re.compile(r"^(prefix|suffix)$"),
    "language": re.compile(r"^(en|de)$"),
    "region_label": re.compile(r"^[A-Za-z][A-Za-z \-]{0,29}$"),
    "country_name": re.compile(r"^[A-Za-z][A-Za-z .\-']{0,59}$"),
    "country": re.compile(r"^[A-Z]{2}$"),
    "news_hl": re.compile(r"^[a-z]{2}(-[A-Z]{2})?$"),
    "news_gl": re.compile(r"^[A-Z]{2}$"),
    "floorplan_apr_pct": re.compile(r"^\d{1,2}(\.\d{1,2})?$"),
    "target_days_supply": re.compile(r"^\d{2,3}$"),
    "gross_margin_pct": re.compile(r"^\d{1,2}(\.\d{1,2})?$"),
}

# Numeric assumptions: (min, max) inclusive. Outside these a figure is a typo, not a policy.
_RANGES = _STOCK_RANGES


def validate_config(cfg: dict) -> dict:
    clean = {}
    for key, value in cfg.items():
        if key not in TENANT_CONFIG_KEYS or value in (None, ""):
            continue
        rule = _RULES.get(key)
        if isinstance(value, (int, float)) and not isinstance(value, bool) and key in _RANGES:
            value = f"{value:g}"                      # the CLI / admin may pass a number; store it as text like the rest
        if rule is None or not isinstance(value, str) or not rule.match(value):
            raise InvalidSetting(f"Invalid value for {key.replace('_', ' ')}.")
        if key in _RANGES and not _RANGES[key][0] <= float(value) <= _RANGES[key][1]:
            raise InvalidSetting(f"Invalid value for {key.replace('_', ' ')}.")
        clean[key] = value
    return clean
