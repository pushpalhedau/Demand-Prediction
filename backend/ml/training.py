import pandas as pd

from backend.core.log import get_logger
from backend.core.request_context import tenant_context
from backend.db.connection import get_db_session
from backend.db.models import Sale
from backend.ml import champion_store
from backend.ml.customer_segmentation import train_customer_segmentation
from backend.ml.lead_scoring import train_xgboost_pipeline

log = get_logger(__name__)


def _group_monthly_series() -> dict[str, pd.Series]:
    """The tenant's whole-group monthly units and revenue (fully booked months only), as the forecast page builds them."""
    session = get_db_session()
    try:
        df = pd.read_sql(session.query(Sale.sale_date, Sale.units_sold, Sale.total_revenue_incl_tax).statement, session.bind)
    finally:
        session.close()
    if df.empty:
        return {}
    df["sale_date"] = pd.to_datetime(df["sale_date"])
    out = {}
    for target in champion_store.TARGETS:
        col = "units_sold" if target == "units_sold" else "total_revenue_incl_tax"
        daily = df.groupby("sale_date")[col].sum()
        daily = daily.reindex(pd.date_range(daily.index.min(), daily.index.max(), freq="D"), fill_value=0)
        out[target] = champion_store.complete_months(daily)
    return out


def train_tenant_models(tenant_id, log=print) -> dict:
    """(Re)train the per-tenant ML models from that tenant's own data."""
    results = {}
    with tenant_context(tenant_id):
        _, err = train_customer_segmentation(n_clusters=5)
        results["segmentation"] = err or "ok"
        _, err = train_xgboost_pipeline()
        results["lead_close"] = err or "ok"
        try:   # the forecast champion is an extra: its failure must never fail the retrain
            for target, status in champion_store.train_for_tenant(tenant_id, _group_monthly_series()).items():
                results[f"forecast_champion[{target}]"] = status
        except Exception as e:  # noqa: BLE001
            get_logger(__name__).warning("Forecast champion precompute failed", exc_info=True)
            results["forecast_champion"] = f"failed: {type(e).__name__}"
    for k, v in results.items():
        log(f"  {k}: {v}")
    return results
