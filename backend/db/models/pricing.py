"""Competitor listings pulled for the market price comparison (tenant-scoped, one row per verified listing)."""

from sqlalchemy import Boolean, Column, DateTime, Float, Integer, Text, UniqueConstraint

from backend.db.connection import Base
from backend.db.models.base import tenant_col, utcnow


class MarketListing(Base):
    """One competitor vehicle that passed verification. Asking price, never a transaction price."""
    __tablename__ = "market_listings"
    __table_args__ = (UniqueConstraint("tenant_id", "fingerprint", name="uq_listing_tenant_fingerprint"),)

    id = Column(Integer, primary_key=True, autoincrement=True)
    tenant_id = tenant_col()
    run_id = Column(Integer, nullable=True, index=True)
    fingerprint = Column(Text, nullable=False)            # identity of one vehicle: source, dealer, trim, year, price
    source = Column(Text, nullable=False)                 # cars.com | autotrader.com | cargurus.com
    url = Column(Text, nullable=False)                    # the cited results page; many listings share one
    brand = Column(Text, nullable=False, index=True)
    model = Column(Text, nullable=False, index=True)
    trim = Column(Text, nullable=True)
    year = Column(Integer, nullable=True)
    condition = Column(Text, nullable=False, default="new")
    price = Column(Float, nullable=False)
    mileage = Column(Integer, nullable=True)
    dealer_name = Column(Text, nullable=True)
    location = Column(Text, nullable=True)                # as listed, e.g. "Austin, TX"
    region = Column(Text, nullable=True, index=True)      # US state name, matched to the dashboard's region filter
    first_seen = Column(DateTime, nullable=False, default=utcnow)
    last_seen = Column(DateTime, nullable=False, default=utcnow)
    active = Column(Boolean, nullable=False, default=True)   # False once a later run no longer sees it


class PriceScrapeRun(Base):
    """One refresh of one brand/model: what was asked, what came back, what survived verification."""
    __tablename__ = "price_scrape_runs"

    id = Column(Integer, primary_key=True, autoincrement=True)
    tenant_id = tenant_col()
    brand = Column(Text, nullable=False)
    model = Column(Text, nullable=False)
    region = Column(Text, nullable=True)
    llm_model = Column(Text, nullable=True)
    status = Column(Text, nullable=False, default="ok")   # ok | no_listings | failed
    proposed = Column(Integer, nullable=False, default=0)   # listings the model returned
    verified = Column(Integer, nullable=False, default=0)   # listings that passed every check
    rejected = Column(Integer, nullable=False, default=0)
    reject_reasons = Column(Text, nullable=True)          # JSON {reason: count}
    sources_consulted = Column(Integer, nullable=False, default=0)
    input_tokens = Column(Integer, nullable=True)
    output_tokens = Column(Integer, nullable=True)
    error = Column(Text, nullable=True)
    created_at = Column(DateTime, nullable=False, default=utcnow, index=True)
