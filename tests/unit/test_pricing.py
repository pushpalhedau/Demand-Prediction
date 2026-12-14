"""Market price comparison: verification of model output, the price rules, and response parsing (no network)."""
from backend.pricing import llm_fetcher
from backend.pricing.engine import recommend
from backend.pricing.validation import listing_key, market_stats, model_matches, norm, price_in_evidence, verify

CATALOG = frozenset({"f150", "f150lightning", "maverick", "camry", "rav4", "rav4hybrid"})


def item(**over):
    base = {"source": "cars.com", "url": "https://www.cars.com/vehicledetail/abc-123/", "brand": "Ford",
            "model": "F-150", "trim": "XLT", "year": 2026, "condition": "new", "price": 48995, "mileage": 12,
            "dealer_name": "Lone Star Ford", "location": "Austin, TX", "state": "TX", "evidence": "Now $48,995"}
    return {**base, **over}


def run(raw, cited=None, msrp=50000):
    cited = {listing_key(r["url"]) for r in raw} if cited is None else cited
    return verify(raw, brand="Ford", model="F-150", msrp=msrp, cited=cited, catalog=CATALOG, current_year=2026)


def test_a_clean_listing_is_accepted_and_its_state_resolved():
    r = run([item()])
    assert len(r.accepted) == 1 and r.accepted[0].region == "Texas" and r.accepted[0].source == "cars.com"


def test_a_url_the_search_never_returned_is_rejected():
    assert run([item()], cited=set()).reasons == {"url_not_in_search_results": 1}


def test_price_must_appear_in_the_quoted_evidence():
    assert run([item(evidence="Great truck, call us")]).reasons == {"price_not_in_evidence": 1}
    assert price_in_evidence(38995, "$38,995.00") and not price_in_evidence(38995, "$39,995")


def test_used_and_foreign_and_far_from_msrp_listings_are_rejected():
    assert run([item(condition="used")]).reasons == {"not_new": 1}
    assert run([item(mileage=41000)]).reasons == {"not_new": 1}
    assert run([item(url="https://example.com/x")]).reasons == {"not_a_listed_source": 1}
    assert run([item(price=15000, evidence="$15,000")]).reasons == {"price_far_from_msrp": 1}
    assert run([item(source="cargurus.com")]).reasons == {"source_mismatch": 1}


def test_wrong_brand_wrong_model_and_stale_model_year():
    assert run([item(brand="Chevrolet")]).reasons == {"wrong_brand": 1}
    assert run([item(model="F-150 Lightning")]).reasons == {"wrong_model": 1}
    assert run([item(year=2022)]).reasons == {"model_year_out_of_range": 1}


def test_model_matching_rules():
    assert model_matches("F-150", "F150", "XLT", CATALOG)
    assert model_matches("RAV4 Hybrid", "RAV4", "Hybrid XLE", CATALOG)
    assert not model_matches("RAV4 Hybrid", "RAV4", "XLE", CATALOG)
    assert not model_matches("F-150", "F-150 Lightning", None, CATALOG)
    assert model_matches("Camry", "Camry SE", None, CATALOG)


def test_duplicates_and_outliers_are_removed():
    a = item()
    assert run([a, dict(a)]).reasons == {"duplicate": 1}
    twin = item(url="https://www.autotrader.com/cars-for-sale/vehicledetails.xhtml?listingId=9", source="autotrader.com")
    assert run([a, twin]).reasons == {"duplicate": 1}                      # same car on two sites

    # one results page lists many different vehicles: they are NOT duplicates of each other
    page = "https://www.cars.com/shopping/ford-f_150-2026/austin-tx/"
    many = [item(url=page, price=48000 + 10 * i, evidence=f"${48000 + 10 * i:,}", dealer_name="Same Dealer") for i in range(4)]
    assert len(run(many, msrp=None).accepted) == 4

    pack = [item(url=f"https://www.cars.com/vehicledetail/{i}/", price=48000 + 100 * i, evidence=f"${48000 + 100 * i:,}",
                 dealer_name=f"D{i}") for i in range(7)]
    wild = item(url="https://www.cars.com/vehicledetail/wild/", price=64000, evidence="$64,000", dealer_name="Wild")
    r = run(pack + [wild], msrp=None)
    assert r.reasons == {"outlier": 1} and len(r.accepted) == 7


def test_brand_is_only_checked_when_supplied():
    no_brand = item()
    del no_brand["brand"]
    assert len(run([no_brand]).accepted) == 1


def test_listing_key_ignores_tracking_but_keeps_the_vehicle_id():
    a = listing_key("https://www.autotrader.com/cars-for-sale/vehicledetails.xhtml?listingId=5&utm_source=x")
    assert a == listing_key("https://autotrader.com/cars-for-sale/vehicledetails.xhtml?listingId=5")
    assert a != listing_key("https://autotrader.com/cars-for-sale/vehicledetails.xhtml?listingId=6")
    assert norm("F-150 ") == "f150"


def test_market_stats_confidence():
    assert market_stats([], 0)["confidence"] == "none"
    assert market_stats([100, 101], 1)["confidence"] == "none"
    assert market_stats([100, 101, 102], 1)["confidence"] == "low"
    assert market_stats([100, 101, 102, 103, 104], 2)["confidence"] == "medium"
    assert market_stats([100 + i for i in range(10)], 3)["confidence"] == "high"


MARKET = {"n": 12, "median": 450.0, "p25": 430.0, "p75": 470.0, "confidence": "high"}
COMMON = {"est_cost_pct": 0.88, "min_margin_pct": 0.03}


def rec(price=500.0, msrp=None, market=MARKET, days=20, overstock=0.0, supply=45.0):
    return recommend(our_price=price, msrp=msrp, market=market, days_in_stock=days, overstock_share=overstock,
                     days_of_supply=supply, **COMMON)


def test_no_suggestion_without_a_trustworthy_market():
    assert rec(market={"n": 2, "confidence": "none"})["action"] == "insufficient"


def test_above_market_comes_down_to_the_median():
    r = rec(price=500)
    assert (r["action"], r["reason"], r["suggested_price"]) == ("lower", "above_market", 450.0)


def test_aged_stock_is_priced_to_the_lower_quartile_to_clear_it():
    r = rec(price=500, days=75)
    assert (r["action"], r["reason"], r["suggested_price"]) == ("lower", "clear_stock", 430.0)


def test_the_margin_floor_stops_a_suggestion_below_cost():
    r = rec(price=500, msrp=500, days=75)          # cost 440, floor 453.2 -> never suggest 430
    assert r["floor_limited"] and r["suggested_price"] >= 453.2 and r["reason"] == "floor_limited"
    assert r["est_margin_pct"] > 0


def test_room_to_raise_only_when_fast_selling():
    assert rec(price=400, supply=15)["action"] == "raise"
    assert rec(price=400, supply=60)["action"] == "hold"


def test_in_line_holds_and_flags_a_price_already_under_the_floor():
    assert rec(price=455)["action"] == "hold"
    r = rec(price=455, msrp=600)                   # floor 544: we are already below it
    assert r["action"] == "hold" and r["reason"] == "below_floor"


def test_parse_lines_reads_the_fixed_format_and_skips_the_rest():
    text = "\n".join([
        "Here are the listings:",
        'LISTING | F\u2011150 | XLT | 2026 | 48,995 | Lone Star Ford | Austin, TX | https://www.cars.com/shopping/x/ | new | "Now $48,995"',
        '- LISTING | F-150 | STX | 2026 | $37165 | (dealer unspecified) | San Antonio, TX | https://www.autotrader.com/y/ | New | "37,165" ([autotrader.com](https://x))',
        "LISTING | F-150 | broken line",
        'LISTING | F-150 | XL | 2026 | Call | Dealer | Austin, TX | https://www.cars.com/z/ | new | "Call for price"',
    ])
    rows = llm_fetcher.parse_lines(text)
    assert [r["price"] for r in rows] == [48995.0, 37165.0]
    assert rows[1]["dealer_name"] is None and rows[1]["condition"] == "new" and rows[1]["evidence"] == "37,165"
    assert rows[0]["url"] == "https://www.cars.com/shopping/x/"


def test_parse_response_collects_cited_urls_and_listings():
    payload = {
        "output_text": 'LISTING | F-150 | XLT | 2026 | 48995 | Lone Star Ford | Austin, TX | https://www.cars.com/vehicledetail/abc-123/ | new | "$48,995"',
        "output": [
            {"type": "web_search_call", "action": {"sources": [{"url": "https://www.cars.com/vehicledetail/abc-123/"}]}},
            {"type": "message", "content": [{"annotations": [
                {"type": "url_citation", "url": "https://www.cargurus.com/Cars/x?listingId=7#listing=7"}]}]},
        ],
        "usage": {"input_tokens": 1000, "output_tokens": 200},
    }
    r = llm_fetcher.parse_response(payload)
    assert len(r.raw) == 1 and r.sources_consulted == 1 and r.input_tokens == 1000
    assert listing_key("https://www.cars.com/vehicledetail/abc-123/") in r.cited
    assert listing_key("https://www.cargurus.com/Cars/x?listingId=7#listing=7") in r.cited
    assert llm_fetcher.parse_response({"output_text": "nothing here", "output": []}).raw == []


def test_a_gap_beyond_a_quarter_is_a_mismatch_not_a_pricing_signal():
    low = rec(price=300, supply=15)                # 33% under the market: not the same car mix
    assert (low["action"], low["reason"], low["suggested_price"]) == ("insufficient", "not_comparable", None)
    high = rec(price=600)                          # 33% over
    assert high["action"] == "insufficient" and high["reason"] == "not_comparable"


def test_a_raise_is_limited_to_ten_percent_in_one_step():
    r = rec(price=400, supply=15, market={"n": 12, "median": 450.0, "p25": 430.0, "p75": 470.0, "confidence": "high"})
    assert r["action"] == "raise" and r["suggested_price"] <= 400 * 1.10 + 5
