# Generic dealer assumptions (Phase 1, without interviews)

Status: **unvalidated defaults.** No dealer has been interviewed. This page lists, in one place, every assumption the
product makes about how a dealer decides what to stock, where it lives in the code, and how a dealer can replace it.
Each one is a defensible starting point, not a finding. When interviews happen (`dealer-interview-kit.md`), these are
the claims to confirm or correct.

## The decision the product assumes

A dealer or dealer group reviews stock about once a month and decides, per vehicle line, whether to **order**, **hold**
or **reduce** (stop ordering and move or discount the surplus). A wrong call costs money two ways: running out before an
order lands loses gross profit, and carrying too much ties up capital that costs floorplan interest.

This is a classic reorder-point and order-up-to decision. It is the shape the Inventory tab already worked in
(reorder worklist, aged-stock worklist); the stock plan adds the forecast and a quantity.

## The assumptions

| # | Assumption | Default | Where | Dealer can change it? | If it is wrong |
|---|---|---|---|---|---|
| 1 | Stock is reviewed and ordered monthly | monthly | design | no | If dealers order weekly or only per factory window, quantities and timing shift |
| 2 | An order placed now arrives after the line's supplier lead time | per-line value from the data; 30 days if missing | `inventory_health.position_frame`, `stock_plan.py` | via the data | Lead times that vary by order type (factory vs dealer trade) are not modelled |
| 3 | An order is triggered when position no longer covers lead time plus a safety buffer | 14 days of demand | `stock_plan.SAFETY_DAYS` | not yet (code constant) | Too low means late orders and stock-outs; too high means over-ordering |
| 4 | An order brings the position up to lead time plus target cover | 60 days of cover | `target_days_supply` | **yes**, per account | Directly scales every order quantity |
| 5 | Healthy days' supply sits between a floor and a ceiling; above the ceiling a line is "reduce" | 45 and 75 days | `repositories/inventory.py` | not yet | Moves the reduce line. Markets and brands differ (fast-turning vs slow-turning) |
| 6 | Floorplan interest on stock | 7.5% a year | `floorplan_apr_pct` | **yes**, per account | Scales every carry-cost figure. It follows benchmark rates (Fed, ECB, BoE), so a fixed default ages |
| 7 | Stock is financed at about invoice cost, not list price | 93% of list | `inventory_health.INVOICE_COST_FACTOR` | not yet | Scales capital figures |
| 8 | Gross profit lost per unit not sold (front-end plus F&I) | 8% of price | `gross_margin_pct` | **yes**, per account | Scales gross-at-risk. It differs by brand, segment and used vs new |
| 9 | A stock-out costs only the lost gross profit | yes | `stock_plan.py` | design | Understates the cost: lost customers, lost service revenue, lost loyalty |
| 10 | Demand level comes from the measured group forecast; the mix across lines comes from the inventory data's own 30-day demand figures. If the data has none, each line's last-30-day sales stand in; if it has neither, no plan is made | scale limited to 0.5x to 2x | `stock_plan.demand_basis`, `demand_scale` | design | If the forecast and the data disagree by more than 2x, the plan uses the data alone and says so. A dealer's file with no demand column no longer produces a "reduce everything" plan |
| 11 | Lines are decided per vehicle across the stores in scope, not per store | per vehicle | `stock_plan._lines` | design | Hides a store that is short while another is long; transfers appear only in the existing worklists |
| 12 | A line selling under about 1 unit every 50 days counts as not selling | 0.02 per day | `stock_plan.MIN_DAILY_DEMAND` | no | Very slow sellers may be cleared when a dealer wants to keep one in stock for showroom or demo use |
| 13 | A one-off loss (gross at risk) and a monthly cost (carry) are separate measures | never added | `stock_plan.py` | design | Adding them would be arithmetic nonsense, so the plan shows both side by side |
| 14 | Data older than 35 days is not "current" | 35 days | `analytics/freshness.py` | no | The plan says how old the data is and which forecast months have already passed, instead of presenting it as current |
| 15 | Stock is what the last snapshot says; open customer orders are **not** modelled | n/a | design | needs a new input | Cars already sold but not yet delivered are invisible, so a line can look overstocked while a customer is waiting. The schema has no open-order or delivery-date data; this needs a new input (see module-audit-and-flow.md, item 9) |

## How a dealer replaces the defaults

Three of these (rows 4, 6, 8) are stored per account in the account settings (no database change) and validated against
sane ranges: floorplan rate 0.5 to 25 percent, target cover 20 to 180 days, gross margin 0.5 to 40 percent. A value
outside the range is rejected when saved through the admin console and ignored if it ever reaches the plan another way.
The screen says whether the figures are generic defaults or the account's own.

## What is deliberately not assumed

- **No market benchmarks.** The product does not claim a "normal" days' supply for the USA or Europe. The 45 to 75 day
  band is the repository's existing default. Real figures vary by brand, season and year and should come from the
  dealer or a cited industry source, not from this document.
- **No pricing, discounting or incentive effect.** The plan is about quantity, not price.
- **No customer data.** The plan uses aggregate sales and stock only (nothing personal), which keeps it clear of the
  GDPR and CCPA questions that customer-level data would raise.

## What the interviews should settle

1. Is monthly the real cycle, and what is the real lead time per brand or order type? (rows 1, 2)
2. What does a dealer actually track: days' supply, aged stock, turn, floorplan per unit per day? (rows 4, 5, 6)
3. What is a real gross per unit, and what does a stock-out cost beyond the gross? (rows 8, 9)
4. Do they decide per store or per group? (row 11)
5. Which of these defaults would they change first? That is the next setting to expose.
