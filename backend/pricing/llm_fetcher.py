"""
Reads competitor listings with OpenAI's web search, restricted to the three listing sites.

Accuracy rests on four things, none of which trusts the model's memory:
  1. the search is limited to Cars.com / Autotrader / CarGurus and anchored on the dealer group's state;
  2. the search runs in plain-text mode, because that is the mode in which OpenAI returns the pages it read
     and the citations it used (strict JSON mode returns neither). We keep every such URL;
  3. the model writes one fixed-format line per vehicle, with a verbatim snippet showing the price. The lines are
     parsed by code. Only if none parse do we fall back to a tool-free extraction pass that merely transcribes the
     text it is given;
  4. validation (backend.pricing.validation) then discards anything whose page the search did not return, whose
     snippet does not show the price, or that is not a plausible new vehicle of the right model.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field

from backend.core.config import get_settings
from backend.core.log import get_logger
from backend.pricing.sources import ALLOWED_DOMAINS
from backend.pricing.validation import listing_key

_log = get_logger("predictax.pricing")

MAX_LISTINGS = 45
MAX_PER_DEALER = 3
FIELDS = ("model", "trim", "year", "price", "dealer_name", "location", "url", "condition", "evidence")


class PricingNotConfigured(RuntimeError):
    """No usable OpenAI key is set."""


@dataclass
class FetchResult:
    raw: list[dict] = field(default_factory=list)
    cited: set[str] = field(default_factory=set)        # listing_key() of every page the search returned or cited
    sources_consulted: int = 0
    input_tokens: int | None = None
    output_tokens: int | None = None
    used_fallback: bool = False


INSTRUCTIONS = f"""You are a careful data extractor for a US car dealer's pricing team. You search Cars.com, \
Autotrader and CarGurus for NEW-vehicle listings and report only what you actually read on those pages.

Rules, all strict:
- Report only vehicles you saw on a page returned by this search, from cars.com, autotrader.com or cargurus.com.
- `price` is the advertised price in USD shown on the page, digits only. If it says "Call" or shows no price, skip it.
- Only NEW vehicles. Skip used and certified pre-owned.
- Report ONLY the exact model asked for. Skip other models, even from the same brand and even when the name starts the same (a "Silverado 1500" request does not include "Silverado 2500"; a plain "RAV4" request excludes hybrids; a "RAV4 Hybrid" request includes only hybrids).
- `trim` must include any powertrain wording the page shows (Hybrid, Plug-in, PHEV, EV, Prime, Turbo), so hybrids and non-hybrids of the same model can be told apart.
- Never estimate, average or invent anything. If you find fewer vehicles, report fewer. Reporting none is correct \
when nothing qualifies.
- Coverage matters: we want the price of EVERY local dealer that has this model in stock, not a sample. Search \
each of the three sites separately, open as many result pages as you need, and keep going until you stop finding \
dealers you have not listed yet.
- Report at least one vehicle for every dealer you find, then add further trims from the same dealer, but no more \
than {MAX_PER_DEALER} vehicles per dealer. Prefer more dealers over more vehicles from one dealer.
- Report at most {MAX_LISTINGS} vehicles in total. The same dealer on two sites counts as one dealer, but list \
each site's price.
- `url` is the address of the page you read it on, and you must cite that page.

Output ONLY lines in exactly this format, one vehicle per line, with no other text:
LISTING | model | trim | model year | price | dealer name | City, ST | url | condition | "verbatim snippet containing the price"

Example:
LISTING | F-150 | XLT | 2026 | 48995 | Lone Star Ford | Austin, TX | https://www.cars.com/shopping/... | new | "Now $48,995"
"""

_EXTRACT_SCHEMA = {
    "type": "object", "additionalProperties": False, "required": ["listings"],
    "properties": {"listings": {"type": "array", "items": {
        "type": "object", "additionalProperties": False, "required": list(FIELDS),
        "properties": {
            "model": {"type": "string"}, "trim": {"type": ["string", "null"]}, "year": {"type": ["integer", "null"]},
            "price": {"type": "number"}, "dealer_name": {"type": ["string", "null"]},
            "location": {"type": ["string", "null"]}, "url": {"type": "string"}, "condition": {"type": "string"},
            "evidence": {"type": "string"},
        },
    }}},
}


def _prompt(brand: str, model: str, msrp: float | None, state: str | None, year: int, wide: bool = False) -> str:
    if wide:
        start = f", starting with {state} and its neighbouring states" if state else ""
        where = f"at dealers across the United States{start}, because there are few near one location"
    else:
        where = f"at every dealer in or near {state}" if state else "at every dealer across the United States"
    anchor = f" Our MSRP for this model averages about ${msrp:,.0f}; use it only to sanity-check." if msrp else ""
    return (f"Find current NEW {year} and {year + 1} {brand} {model} listings {where} on Cars.com, Autotrader and "
            f"CarGurus, with each vehicle's advertised price. Cover all the local dealers that stock it, across "
            f"several cities, not just the first page of results.{anchor}")


def _client():
    from openai import OpenAI

    key = get_settings().openai_api_key
    if not key or key.startswith("sk-dummy"):
        raise PricingNotConfigured("OPENAI_API_KEY is not set.")
    return OpenAI(api_key=key, timeout=180.0, max_retries=2)


def _supports_temperature(model: str) -> bool:
    return not model.startswith(("o1", "o3", "o4", "gpt-5"))


def collect_urls(response: dict) -> tuple[set[str], int]:
    """Every page the web search returned or the answer cited, as listing keys, plus how many sources were read."""
    keys: set[str] = set()
    sources = 0
    for item in response.get("output") or []:
        if item.get("type") == "web_search_call":
            for s in (item.get("action") or {}).get("sources") or []:
                if s.get("url"):
                    keys.add(listing_key(s["url"]))
                    sources += 1
        elif item.get("type") == "message":
            for part in item.get("content") or []:
                for a in part.get("annotations") or []:
                    if a.get("type") == "url_citation" and a.get("url"):
                        keys.add(listing_key(a["url"]))
    return keys, sources


def _text(response: dict) -> str:
    if response.get("output_text"):
        return response["output_text"]
    return "".join(part.get("text") or "" for item in response.get("output") or []
                   if item.get("type") == "message" for part in item.get("content") or [])


_LEAD = re.compile(r"^[\s>*\-•\d.)]*LISTING\s*\|", re.IGNORECASE)
_URL = re.compile(r"https?://[^\s)\]>\"']+")


def _int(text: str) -> int | None:
    m = re.search(r"\d{4}", text or "")
    return int(m.group()) if m else None


def parse_lines(text: str) -> list[dict]:
    """The fixed-format LISTING lines, parsed by code. Malformed lines are skipped, never guessed at."""
    out: list[dict] = []
    for line in text.splitlines():
        if not _LEAD.match(line):
            continue
        cells = [c.strip() for c in line.split("|", 9)[1:]]
        if len(cells) < len(FIELDS):
            continue
        model, trim, year, price, dealer, location, url, condition, evidence = cells[:9]
        url_match = _URL.search(url)
        amount = re.search(r"\d+(?:\.\d+)?", price.replace(",", ""))
        if not url_match or not amount:
            continue
        dealer = "" if re.search(r"unspecified|unknown|n/a|not (listed|shown)", dealer, re.I) else dealer
        out.append({"model": model, "trim": trim or None, "year": _int(year), "price": float(amount.group()),
                    "dealer_name": dealer or None, "location": location or None,
                    "url": url_match.group().rstrip(".,;"), "condition": condition.lower().strip(),
                    "evidence": re.split(r'["”]\s*\(', evidence.strip().strip('"“'))[0]})
    return out


def _extract_fallback(client, text: str, usage: dict) -> list[dict]:
    """No lines parsed: have a tool-free model transcribe the text into the same fields. It adds no information."""
    s = get_settings()
    response = client.responses.create(
        model=s.openai_extract_model,
        instructions=("Transcribe the vehicle listings in the text into the schema. Copy values exactly as written; "
                      "never infer or add any. `evidence` is a verbatim snippet from the text showing the price. "
                      "If the text has no priced listings, return an empty list."),
        input=text,
        text={"format": {"type": "json_schema", "name": "listings", "strict": True, "schema": _EXTRACT_SCHEMA}},
    ).model_dump()
    u = response.get("usage") or {}
    usage["input"] += u.get("input_tokens") or 0
    usage["output"] += u.get("output_tokens") or 0
    try:
        return [x for x in json.loads(_text(response)).get("listings", []) if isinstance(x, dict)]
    except json.JSONDecodeError:
        return []


def parse_response(response: dict) -> FetchResult:
    cited, sources = collect_urls(response)
    usage = response.get("usage") or {}
    return FetchResult(raw=parse_lines(_text(response)), cited=cited, sources_consulted=sources,
                       input_tokens=usage.get("input_tokens"), output_tokens=usage.get("output_tokens"))


def fetch_listings(*, brand: str, model: str, msrp: float | None, state: str | None, year: int,
                   city: str | None = None, wide: bool = False, client=None) -> FetchResult:
    """One web-search call for one nameplate. `client` is injectable so tests never touch the network."""
    settings = get_settings()
    client = client or _client()
    location = {"type": "approximate", "country": "US", **({"region": state} if state else {}),
                **({"city": city} if city and not wide else {})}
    kwargs: dict = {}
    if _supports_temperature(settings.openai_pricing_model):
        kwargs["temperature"] = 0
    response = client.responses.create(
        model=settings.openai_pricing_model,
        instructions=INSTRUCTIONS,
        input=_prompt(brand, model, msrp, state, year, wide),
        tools=[{"type": "web_search", "search_context_size": "high", "user_location": location,
                "filters": {"allowed_domains": list(ALLOWED_DOMAINS)}}],
        tool_choice="required",
        include=["web_search_call.action.sources"],
        **kwargs,
    ).model_dump()
    result = parse_response(response)
    text = _text(response)
    if not result.raw and "$" in text and "LISTING" not in text.upper():
        usage = {"input": result.input_tokens or 0, "output": result.output_tokens or 0}
        result.raw, result.used_fallback = _extract_fallback(client, text, usage), True
        result.input_tokens, result.output_tokens = usage["input"], usage["output"]
    return result
