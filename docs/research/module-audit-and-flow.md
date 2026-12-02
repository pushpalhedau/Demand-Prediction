# Module audit and the one-flow design (Phase 2)

Status: audit done (read-only), flow designed, first slice built (forecast headline + measured accuracy). The rest is
sequenced below and should be shaped by the dealer interviews (see `dealer-interview-kit.md`).

Method and limits: a read-only pass over the seven tabs (routers, services, analytics, web features). It skimmed
headers, signatures and the main paths, not every line. Anything marked "not verified" was not read.

## What the audit found

- **The tabs do not link to each other.** The only links in `web/src` are a CSV download, an external news link and
  the sidebar. Nobody can click from "this store is behind" to "so what do I do".
- **Only two places produce something a dealer can act on:** the Executive Overview's ranked plays (`generate_plays()`
  in `backend/analytics/decision_engine.py`) and the Inventory tab's reorder and aged-stock lists
  (`aged_actions()` in `backend/analytics/inventory_health.py`; "Reorder priorities" is the stock plan's Order list split by store, `stock_plan.split_by_store`, so its quantities, capital and gross at risk add up to the plan), plus the Customers tab's
  contact queue and CSV.
- **There is no store of recommendations or outcomes,** so nothing can be tracked or scored. (Added in this pass, see
  "Track" below.)
- **Data input is operator-only** (`services/imports.py`, `api/routers/admin_imports.py`, `web/src/admin`). A dealer
  cannot upload their own history.
- **Two forecast models disagree.** The Overview plays use a separate seasonal run-rate (`project_series`), the
  Inventory tab uses recent daily demand, and the Forecasting tab uses its own model. Numbers can conflict across tabs.
- **Money figures are benchmark-derived, not the dealer's costs:** gross 5.1% of ASP, F&I 3.0%, floorplan APR 7.5%,
  invoice factor 0.93 (`decision_engine.py`, `benchmarks.py`, `inventory_health.py`). The what-if elasticities and the
  supply-drag curve are hardcoded (`what_if.py`), not fitted from the dealer's data.
- **Likely dead code:** `recommend_alternatives`, lease-return, trade-in and placement helpers in
  `services/inventory.py` have no route or UI calling them (checked by search only, not verified further). The only
  inventory endpoint is `GET /inventory/stock-health`.
- **Duplicated logic:** `estimated_gross` exists in both `services/customers.py` and `services/stores.py`;
  `_play_aged_inventory` duplicates `aged_actions`.

## Keep / merge / cut

| Tab | Question it answers | Can the user act on it? | Verdict | Role in the flow |
|---|---|---|---|---|
| Executive Overview | How are we tracking against plan, and what should I do now? | Yes: ranked plays with a money impact and confidence. Group-level, not per variant | **KEEP**, make it the Track home and the home of the plays | Track |
| Demand Forecasting | What will demand be, and how does it move with fuel, rates, days' supply? | No: charts and what-if only. No stock or order output | **MERGE** into the Forecast step; its output must feed Recommend | Forecast |
| Inventory & Placement | What is short, what is aged, what is it costing me? | Yes: reorder priorities and aged-stock actions with money at risk. Not forward-looking (uses recent demand) | **KEEP**, make it the Recommend step and feed it the forecast | Recommend |
| Comparative Analytics | Why did the result move year on year, by which driver? | No: display only | **DEMOTE** to a drill-down ("why did the result differ from the plan") | Context under Track |
| Regional / Store Performance | Which stores lead or lag? | No per-store action; the Overview plays already cover the same leaderboard | **DEMOTE** to a drill-down linked from the plays | Context |
| Customer Intelligence | Whom do I contact, how likely is this lead to close? | Yes: retention queue and CSV, lead scoring. A sales-CRM tool, not a stock decision | **KEEP** as a separate "sales actions" module, outside the core flow | Side module |
| Market Sentiment | Is news pushing demand up or down, does it agree with the forecast? | No: display plus a generated briefing | **DEMOTE** to a signal inside the Forecast | Context |

## The single flow

```
 INPUT                 FORECAST               RECOMMEND                    TRACK
 dealer uploads   ->   next-quarter demand -> order / hold / reduce    ->  each recommendation is logged,
 stock + sales         with a measured        per variant, with reasons     later scored against what
 history               error and honest       and money impact (floorplan   actually sold; hit rate and
 (today: operator      range                  carry, gross at risk, aged    dollars shown on the Overview
 only)                 (sentiment is a        burn)
                       signal here)           
                                              CONTEXT (drill-downs): Comparative, Store Performance, Sentiment
                                              SIDE MODULE: Customer Intelligence
```

## What is built, what is next

| # | Change | Size | State |
|---|---|---|---|
| 1 | Forecast with measured accuracy: champion model, honest range, typical and bad-quarter error, one headline number (3-month view) | M | **Built** (evidence in `champion-findings.md`) |
| 2 | Precompute the slow part when models retrain, read it on the page | M | **Built** (`backend/ml/champion_store.py`) |
| 3 | Forecast log: record each forecast and score it against actuals (the Track step's foundation) | M | **Built, off by default** (`FORECAST_LOG`), tested on the local database only |
| 4 | One forecast feeding stock decisions | M | **Built for the stock plan** (demand level scaled to the measured forecast). The Overview plays still use their own run-rate model; not changed, to avoid moving numbers on existing users |
| 5 | Per-variant recommendation engine: order / hold / reduce with quantity and money impact | L | **Built on generic assumptions** (`backend/analytics/stock_plan.py`, `GET /inventory/stock-plan`, panel at the top of the Inventory tab). The assumptions are unvalidated, see `generic-dealer-assumptions.md` |
| 6 | Link the tabs and make it one flow | S/M | **Built:** a guided **Monthly Plan** page (`/plan`, first in the sidebar, where sign-in lands): 1 what will sell, 2 what to do about stock, 3 why it matters (where the revenue came from, and which plays are costing or earning profit, each with a button to the dashboard behind it). The "how our forecasts have done" section was removed from the page by request; forecast tracking still records in the background. The sidebar is grouped into "Your plan" and "Explore the numbers". Overview play cards open the tab behind them; the forecast panel and stock plan link to each other. **Not done:** deep links to a specific row (an order line opens the stock plan, not that line), a "back to plan" cue on the explore pages, marking an action done (needs saved state), and removing or merging any dashboard |
| 7 | Editable cost assumptions, and dealer self-serve upload | M | **Assumptions built** (floorplan rate, target cover, gross margin, per account, validated; no database change). **Upload not built:** it needs mapping and validation UX and is the next big item |
| 8 | Remove or wire up the dead lease / trade-in / placement code; merge the duplicated helpers | S | Not done: needs confirmation that nothing calls it before deleting |
| 13 | Executive Overview aligned with the Plan: one shared projection (`backend/services/projection.py`) feeds the trend chart, year-end pace, comparison forecast and demand plays, using the Plan's forecast where it applies; the "vs last year" KPIs use one shared last-12-months window (`trailing_year_windows`); the duplicate action cards and the stores list became pointers to the Plan and Store Performance; the second view is renamed "Plan vs target" | M | **Built.** Fixed a defect: for any window over a year the old KPIs compared the window with a copy shifted back one year (almost the same period), so "+15.4%" was meaningless. They now show the last 12 months against the 12 before |
| 14 | Days-to-close play made honest: worded as a possible cost with its assumption stated (1.7% of sales per extra day, up to 15%, not measured from lost enquiries), always low confidence, and withheld with an explanatory note when the delay is long enough to hit the 15% ceiling (the days-to-close figure stays on Store Performance) | S | **Built** (`decision_engine._play_velocity`, `velocity_withheld`) |
| 15 | "Plan vs target" header rebuilt in plain words: one question ("Are we on track for the yearly sales target?"), one sentence answer, a bar and three labelled figures (sold in the last 12 months, expected in the next 12, yearly target), what closing the gap takes per store per month, and the profit as a labelled estimate. "The year lands" wording removed because it meant the next 12 months | S | **Built** (`TargetSummary` in `overview/recommendations.tsx`) |
| 16 | Forecast page: the "measured accuracy" panel moved from the middle to a closing section with the old "Plan" block, which was cut down to one line and the "See what to order" button (it repeated the headline numbers); the closing section only describes accuracy when the headline is the measured model (3-month view); dotted forecast lines no longer animate, so Recharts cannot cut them short (forecast, comparison, Overview projection, sentiment check) | S | **Built** (`ForecastClosing` in `forecasting/champion-panel.tsx`) |
| 17 | Inventory & Placement on the same demand as the Demand Forecast tab: every demand-based card, chart, list and the Overview's stock plays read the dealer file's per-line shares scaled to the forecast's next month (`stock_plan.align_to_forecast`); coverage demand over 30/60/90 days is the running total of the forecast months (90 days = the forecast's three-month total); holding-cost and gross-at-risk figures use the account's own floorplan rate and gross margin; the stock plan's explanatory sentences removed; the reorder and aged lists are paged ten at a time (all rows returned, up to 200) without the Coverage, Urgency and Suggested action columns | M | **Built.** Also fixed a defect found while checking continuity: the Overview's aged-stock play added up per-car daily holding rates instead of multiplying by the cars (so it said about 28 a day where the Inventory page said about 789) and valued the cars at list price instead of invoice cost; both now use the Inventory page's definitions (`decision_engine.aged_by_store`). Visible consequence on the demo: days of supply moved from 48 to 37 (below the 45-75 band) because the forecast is 31% above the dealer file's own demand figure |
| 9 | Committed demand: customer orders already taken but not yet delivered (and have no stock for), shown apart from forecast-driven ordering | M | **Not built: no data.** The schema has no open-order or delivery-date fields. Needs a new optional input (vehicle, quantity, promised date), a new table (migration, tested locally first, run on production only with your approval) and an import mapping. Recommended next |
| 10 | Sentence catalog: every play, horizon and note in English and German, tested exhaustively; "what we could and could not check" notes so an empty list is never blank | M | **Built** (`backend/analytics/play_text.py`, `tests/unit/test_play_text.py`). Added the missing opposite case (demand rising while stock is low) |
| 11 | Data freshness: how old the data is relative to today, past months marked, banner | S | **Built** (`backend/analytics/freshness.py`) |
| 12 | Forecast tracking ON by default, recorded at every retrain and import, with an explicit status when the table is missing | S | **Built.** Production needs `init-db` on deploy (see `operations.md`) |

What the generic approach cannot settle: whether dealers decide per store or per group, what the real lead times and
costs are, and which default to expose next. Those are the questions in `dealer-interview-kit.md`.

## Inventory & Placement: the action queue
- `stock_plan.build_actions` turns the plan into ranked actions (order, move between stores, defer inbound, clear surplus); `plan_transfers` finds stores about to run dry next to stores holding too much of the same vehicle.
- Approving an action is a projection, not a record: the browser sends the approved action ids (`commit` on `GET /api/inventory/stock-plan`), `build_plan_with_commitments` replays them on the position frame (orders become inbound, deferrals and clears remove units, moves shift stock) and rebuilds the plan, so the queue and the Order / Reduce tables always agree. Ids that no longer match a recommendation are ignored. Nothing is stored server-side; decisions live in the browser (`web/src/features/inventory/decisions.ts`). Saving them for a team would need a table (migration; ask first).
- `GET /api/inventory/stock-health` takes the same `commit` ids, so the KPI cards and the Coverage chart follow approvals too (`apply_commitments` keeps `units_ordered`, `transit_stock`, `current_stock` and the holding-cost columns in step so the KPIs and coverage are simply re-derived).

## Comparative Analytics: where to look
- `yoy_attribution.watch_cards` picks, per dimension (store, franchise, segment), the entities furthest behind and ahead of the group's pace (own deviation of at least `WATCH_MIN_DEV_PCT`, 3%; at most 3 behind and 2 ahead), with the gap in units or revenue and, for stores, how the other stores of the franchise moved. `GET /api/comparison/drivers` returns them as `watch` beside a short `rows` list (5 biggest gains and drops) for the bars.
- Each card links to the module that explains it (Store Performance with `?q=<store>`, Inventory and Demand Forecast with the brand or segment filter), offers a note to copy and a reviewed mark (browser only, `lib/local-set.ts`).
- The revenue story (volume, price and mix, selling days, stores opened or closed) now lives on this tab (`features/comparison/revenue-story.tsx`); the Monthly Plan keeps its one-line answer and a link. The three number cards, the star and the only-unusual-moves checkbox, and the numbered sentences (`movement_sentences`) were removed.
- Not built yet: a likely-cause line per card (out of stock, fewer leads) needs data from the other modules.

## Store Performance: group view and one page per store
- **Store scope.** The dashboard filters gained `store` (a dealer id). `apply_sale_filters`, `apply_inventory_filters`, `apply_dealer_scope`, the lease queries and the Prophet training (`dealer_id`) honour it, and `projection.SCOPE_KEYS` counts it as a narrowed (non-group) view, so the precomputed group forecast is never shown for one store. On the web it comes from the address on `/regional/<id>` and from `?store=` elsewhere (`lib/filters.tsx`).
- **Store page** (`/regional/<id>`, `features/store/store-page.tsx`): the Monthly Plan's three steps for one store (forecast, the stock action queue, the year against last year with the revenue story and segment bars), a strip of the store's own figures against the group's (`GET /api/regional/store/{id}`: row, ranks, group figures), and buttons to Comparative Analytics, the Monthly Plan and the store's stock plan (`/inventory?store=<id>`).
- **Action ids of a single store** are prefixed with its id (`stock_plan.build_plan(id_prefix=)`), so an approval on a store page never marks the group's card with the same vehicle and quantity.
- **Group view** (`features/regional/regional-page.tsx`): the strongest-vs-weakest block and the rank bars were removed; "Stores to act on" cards (behind plan, going backwards, ahead) link to the store page and the store's stock; one sortable table lists every store and its name opens the page. The Monthly Plan lists the three stores furthest behind target with the same link, and the comparison cards link to the store page by dealer id.
- **Limits:** a store's forecast is noisier than the group's (fewer sales a month); moves between stores need the group view (Inventory); customer data on the page is what the scorecard carries (close rate, days to close).
- The group page opens a store three ways: a "View a store's insights and action items" picker under the headline, the "Stores to act on" cards, and an "Insights & actions" button (with a status tag: behind plan, going backwards, on pace, ahead) on every row of the all-stores table. The estimated-margin column was dropped from that table to make room.
- The store page opens with an identity header (name, brand, city, status tag, rank chips, previous and next store in the group page's order), a "What needs attention" row (distance to the yearly target, growth against the group, open stock actions; each jumps to its section), five figure cards against the group (a target bar on pace, plain "points above" and "days faster" differences), then the three plan steps and a "Stores like this one" list (same brand, else same region). The breadcrumb reads Home › Store Performance › the store's name (`components/layout/crumbs.tsx`).

## Customer Intelligence: who to contact, and one page per customer
- **Main page** (`features/customers/retention.tsx`): a "Find a customer" box (`GET /api/customers/search`), three figure cards, "Who to contact now" cards (one per reason in the contact list: customers, identified gross, a click narrows the list below to them; `retention.queue_summary`), the contact list (name and an "Insights & actions" button open the customer's page), the ownership-cycle chart and an open six-column segment table. Median income and average credit score were dropped from that table.
- **Customer page** (`/customers/<id>`, `features/customers/customer-page.tsx`, `GET /api/customers/{id}`): why they are on the contact list and the play, a message ready to copy, mark contacted or snooze 30 days (browser only, `lib/local-map.ts`), the owning store's page, lifetime value, cycle and risk, the lease ahead, every deal, and Previous / Next along the contact list. The breadcrumb reads Home > Customer Intelligence > the customer.
- **Privacy:** `retention.profile` builds the payload from an explicit list of fields. Age, gender, nationality, occupation, income, credit score, postal code and years at address never leave the server for this page (unit-tested). The contact-list CSV drops the new `customer_id` column.
- **Not built:** a click-through from the cycle chart's bands (the contact list holds flagged customers, not every band), and shared contacted/snoozed marks (they would need a table).

