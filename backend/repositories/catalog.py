"""Reference data for the filter controls."""
from sqlalchemy import distinct
from sqlalchemy.dialects.postgresql import array_agg
from sqlalchemy.orm import Session

from backend.db.models import Sale


def get_unique_filter_options(session: Session) -> dict:
    """Distinct regions, cities, categories, fuel types, brands and years present in the tenant's sales.

    One statement, one scan: six separate DISTINCT queries cost six round trips to a remote database.
    """
    columns = {"regions": Sale.region, "cities": Sale.city, "categories": Sale.vehicle_category,
               "fuel_types": Sale.fuel_type, "brands": Sale.brand, "years": Sale.year}
    row = session.query(*[array_agg(distinct(col)) for col in columns.values()]).one()
    return {name: sorted(v for v in (values or []) if v) for name, values in zip(columns, row)}


def get_cities_in_region(session: Session, region: str) -> list[str]:
    rows = session.query(Sale.city).filter(Sale.region == region).distinct().all()
    return sorted(c[0] for c in rows if c[0])
