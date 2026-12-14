"""The sites we read, and the wording that must travel with every number taken from them."""

SOURCES: dict[str, dict[str, str]] = {
    "cars.com": {"name": "Cars.com", "url": "https://www.cars.com"},
    "autotrader.com": {"name": "Autotrader", "url": "https://www.autotrader.com"},
    "cargurus.com": {"name": "CarGurus", "url": "https://www.cargurus.com"},
}

ALLOWED_DOMAINS = tuple(SOURCES)

DISCLAIMER = (
    "Competitor prices are advertised (asking) prices for new vehicles, read from public listings on dealer websites "
    "and sites such as Kelley Blue Book, Autotrader, Cars.com and CarGurus with an AI-assisted web search. They are not "
    "transaction prices, may be out of date or incomplete, and exclude taxes, fees and incentives. Each listing is "
    "checked against its source page and the price it quotes, but accuracy is not guaranteed. Price suggestions are "
    "advisory only; PredictaX is not affiliated with these sites. Your margin is an estimate, because no dealer cost "
    "is on file."
)


def domain_of(host: str) -> str:
    """The site a hostname belongs to (www and subdomains dropped): 'www.kbb.com' -> 'kbb.com'."""
    parts = (host or "").lower().removeprefix("www.").split(".")
    return ".".join(parts[-2:]) if len(parts) >= 2 else ""


def source_for_host(host: str) -> str | None:
    """The registered source a hostname belongs to (subdomains included), or None."""
    host = (host or "").lower().removeprefix("www.")
    for domain in SOURCES:
        if host == domain or host.endswith("." + domain):
            return domain
    return None
