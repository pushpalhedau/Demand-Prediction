export type Lang = "en" | "de";

export interface Organisation {
  name: string;
  currency: string;
  currency_symbol: string;
  symbol_position: "prefix" | "suffix" | null;
  language: Lang;
  region_label: string | null;
  country: string;
}

export interface Me {
  user: { email: string; role: string };
  organisation: Organisation;
  ready: boolean;
  tabs: string[];
  data_range: { from: string | null; to: string | null };
  has: Record<string, boolean>;
}

export interface FilterOptions {
  regions: string[];
  cities: string[];
  categories: string[];
  fuel_types: string[];
  brands: string[];
  years: number[];
}

/** A dated point of a monthly series, as the API serialises pandas Series. */
export interface Point {
  x: string;
  y: number | null;
}

export interface Kpis {
  /** Which period the figures describe: "last_12_months" when the chosen dates span more than a year. */
  window?: { basis: "last_12_months" | "selected_period"; start: string | null; end: string | null };
  total_sales: number;
  total_sales_delta: number | null;
  total_revenue: number;
  total_revenue_delta: number | null;
  target_attainment_pct: number | null;
  target_attainment_delta: number | null;
  ttm_units: number;
  annual_target: number;
  finance_lease_penetration: number | null;
  finance_lease_penetration_delta: number | null;
}

export interface Glance {
  kpis: Kpis;
  trend: {
    revenue?: Point[];
    units?: Point[];
    revenue_projection?: Point[];
    units_projection?: Point[];
  };
  by_category: { vehicle_category: string; sales: number }[];
  by_fuel: { fuel_type: string; sales: number }[];
  stores: { dealer_name: string; city: string; units: number; revenue: number }[];
  store_average_units: number | null;
}

export interface Play {
  title: string;
  detail: string;
  category: string;
  confidence: "High" | "Medium" | "Low";
  horizon: string;
  impact_amt: number;
  accent: string;
  scenario?: string;
  direction?: "out" | "missing" | "unlock";
  money?: string;
  why?: string;
}

export interface RevenueStory {
  status: "ok" | "no_prior_year" | "not_comparable";
  start?: number;
  end?: number;
  delta?: number;
  delta_pct?: number;
  parts?: { key: "volume" | "price_mix" | "selling_days" | "network" | "other"; amount: number }[];
  window_end?: string;
  opened?: string[];
  closed?: string[];
}

export interface Recommendations {
  landing: {
    attainment_pct?: number | null;
    unit_gap?: number;
    gap_per_store_month?: number;
    annual_target?: number;
    ttm_units?: number;
    projected_12m_units?: number;
    n_stores?: number;
    history?: Point[];
    projection?: Point[];
  };
  plays: Play[];
  notes?: { key: string; text: string }[];
  gross_per_unit: number;
}

/* ── Store performance ─────────────────────────────────────────────────────────────────────────────────────── */
export interface StoreRow {
  dealer_id: string;
  dealer_name: string;
  brand: string;
  city: string | null;
  region: string | null;
  latitude: number | null;
  longitude: number | null;
  units_sold: number;
  revenue: number;
  est_gross: number;
  attainment_pct: number | null;
  yoy_units_pct: number | null;
  close_rate: number | null;
  avg_days_to_close: number | null;
  top_category: string | null;
  /** Trailing 12 months, the 12 before, and the store's own yearly target (absent for stores without one). */
  ttm_units?: number;
  prior_ttm_units?: number;
  annual_target_units?: number | null;
}
export interface Scorecard {
  rows: StoreRow[];
  behind_plan_pct: number;
}
/** One store in the context of the group: its row, where it ranks, and the group's own figures to read it against. */
export interface StoreDetail {
  status: "ok";
  store: StoreRow & { annual_target_units: number | null; ttm_units: number; prior_ttm_units: number };
  n_stores: number;
  rank: { units: number | null; pace: number | null; growth: number | null; n_pace: number; n_growth: number };
  group: { yoy_units_pct: number | null; median_attainment_pct: number | null; close_rate: number | null; avg_days_to_close: number | null };
  behind_plan_pct: number;
}

/* ── Comparative analytics ─────────────────────────────────────────────────────────────────────────────────── */
export type Measure = "units" | "revenue";
export interface Tracking {
  status: "ok" | "no_sales" | "no_history";
  windows?: { cur_label: string };
  comparable?: boolean;
  year?: number;
  rows?: { month: number; last_year: number | null; booked: number | null; forecast: number | null }[];
  has_forecast?: boolean;
  complete_year?: boolean;
  projected_total?: number;
  last_year_total?: number;
  projected_yoy_pct?: number | null;
}
export type Dimension = "store" | "brand" | "category";
/** One entity (store, franchise or segment) worth a look: how far it is from the group's pace, in percent and in units or money. */
export interface WatchCard {
  kind: "behind" | "ahead";
  name: string;
  brand: string | null;
  /** Stores only: the dealer id, for the link to the store's own page. */
  store_id: string | null;
  base: number;
  cur: number;
  total_pct: number;
  group_pct: number;
  gap: number;
  own_dev_pct: number;
  significant: boolean;
  /** Stores only: how the other stores of its franchise moved against the group (percent), when there are any. */
  sibling_dev_pct: number | null;
}
export interface Drivers {
  status: "ok" | "no_prior_year";
  dimension?: Dimension;
  specific_label?: string;
  n_significant?: number;
  rows?: { name: string; total: number; structural: number; specific: number; significant: boolean }[];
  watch?: WatchCard[];
}

/* ── Demand forecast ───────────────────────────────────────────────────────────────────────────────────────── */
export interface Lever {
  key: string;
  unit: string;
  current: number;
  min: number;
  max: number;
  step: number;
}
export interface ForecastOptions {
  brands: string[];
  levers: Lever[];
  average_loan: number;
}
export interface ChampionAccuracy {
  status: "measured" | "not_measured_yet" | "not_enough_history" | "unavailable";
  method?: string;
  quarter_error_pct?: number;
  bad_quarter_error_pct?: number | null;
  baseline_quarter_error_pct?: number;
  scored_quarters?: number;
  months?: number;
  needed_months?: number;
  range_level_pct?: number;
}
export interface ChampionBlock {
  accuracy: ChampionAccuracy;
  method: string | null;
  aligned?: boolean;
  forecast: { x: string; expected: number; low: number | null; high: number | null }[];
  total: { expected: number; low: number | null; high: number | null; level_pct: number | null } | null;
  track_record?: {
    status: "on" | "off" | "unavailable";
    logged?: number;
    scored?: number;
    with_range?: number;
    inside_range_pct?: number | null;
    avg_miss_pct?: number | null;
    next_to_score?: string | null;
  } | null;
  vs_current: { champion_expected: number; current_expected: number; current_vs_champion_pct: number | null } | null;
}
export interface ForecastReport {
  status: "ok" | "no_data" | "insufficient_history" | "horizon_too_short";
  target?: string;
  horizon_months?: number;
  headline?: {
    expected: number;
    low: number;
    high: number;
    yoy_pct: number | null;
    run_rate: number;
    run_rate_delta_pct: number | null;
    confidence_pct: number;
  };
  history?: { x: string; y: number }[];
  forecast?: { x: string; expected: number; low: number; high: number }[];
  champion?: ChampionBlock;
  freshness?: { as_of?: string; age_days?: number; stale?: boolean; past_months?: string[] };
  headline_source?: "champion" | "current";
  current_model?: { expected: number; low: number; high: number };
  busiest_month?: number;
  seasonality?: {
    monthly: { month: number; effect: number }[] | null;
    weekly: { day: number; effect: number }[] | null;
  };
  what_if?: { net_pct: number; active: boolean; value_shift: number; average_loan: number; loan_months: number };
}

/* ── Customers ─────────────────────────────────────────────────────────────────────────────────────────────── */
export interface Retention {
  status: "ok" | "no_customers";
  records?: number;
  buyers?: number;
  repeat_rate_pct?: number;
  repeat_share_pct?: number;
  queue_total?: number;
  queue_stores?: string[];
  queue_reasons?: Record<string, number>;
  /** One row per reason, most actionable first: the customers, the identified gross, the play and the soonest lease end. */
  queue_summary?: { reason: string; play: string; customers: number; opportunity_amt: number; soonest_days: number | null }[];
  book?: { band: string; customers: number; lifetime_value: number }[];
  segments?: {
    segment: string;
    customers: number;
    share_pct: number;
    lifetime_revenue: number;
    avg_deal_value: number;
    repeat_rate_pct: number;
    lease_pct: number;
    median_income: number;
    avg_credit: number;
    months_since_deal: number | null;
  }[];
}
export interface QueueRow {
  customer_id: string;
  name: string;
  store: string | null;
  reason: string;
  play: string;
  when_days: number | null;
  vehicle: string | null;
  months_since_last_deal: number | null;
  opportunity_amt: number;
  email_opt_in: boolean | null;
}
/** What outreach needs to know about one customer. Income, credit score, age, gender and nationality are never sent. */
export interface CustomerDetail {
  status: "ok";
  customer: {
    customer_id: string;
    name: string | null;
    customer_type: string | null;
    city: string | null;
    region: string | null;
    segment: string | null;
    email_opt_in: boolean | null;
    preferred_fuel: string | null;
    preferred_category: string | null;
  };
  relationship: {
    lifetime_revenue: number;
    deals: number;
    first_deal: string | null;
    last_deal: string | null;
    months_since_last_deal: number | null;
    cadence_months: number | null;
    churn_risk: number | null;
    loyalty: number | null;
    marketing_response: number | null;
  };
  lease: { maturity_date: string; days: number; vehicle: string | null; store: string | null; store_id: string | null } | null;
  why: { reason: string; play: string; when_days: number | null; vehicle: string | null; opportunity_amt: number; store: string | null; store_id: string | null } | null;
  deals: { date: string | null; vehicle: string; category: string | null; financing: string | null; lease_maturity: string | null; revenue: number | null; units: number | null; store: string | null; store_id: string | null }[];
  position: { index: number; total: number; prev_id: string | null; next_id: string | null } | null;
}
export interface CustomerHit {
  customer_id: string;
  name: string | null;
  city: string | null;
  segment: string | null;
  listed: boolean;
}
export interface QueuePage {
  total: number;
  rows: QueueRow[];
}
export interface NumericRange {
  lo: number;
  hi: number;
  p50: number;
}
export interface LeadStatus {
  state: "not_trained" | "trained" | "cannot_train";
  /** Why the model could not be trained (English, written for the account's administrator). */
  message?: string;
  weak?: boolean;
  /** Inputs this account has no data for; the form leaves them out. */
  missing_features?: string[];
}
export interface LeadForm {
  stores: { store: string; city: string; region: string; brand: string }[];
  model: {
    options: Record<"occupation" | "vehicle_category" | "fuel_type" | "marketing_channel", string[]>;
    stats: Partial<Record<"age" | "annual_income" | "credit_score" | "base_price", NumericRange>>;
  } | null;
  status: LeadStatus;
  relationships: ("new" | "service" | "repeat")[];
}
export interface LeadScore {
  close_probability: number;
  explanations?: { feature: string; score: number; direction: "positive" | "negative" }[];
  explainer_used?: string;
}

export interface StockPlanLine {
  vehicle: string; stores: number; on_hand: number; inbound: number; monthly_demand: number; lead_days: number;
  net_days_supply: number | null; action: "order" | "reduce"; qty: number;
  gross_at_risk?: number; capital_needed?: number; stockout_before_arrival?: boolean;
  capital_tied?: number; carry_per_month?: number; defer_inbound?: number; not_selling?: boolean; aged_units?: number;
}
export interface AgedLine {
  dealer: string; vehicle: string; units: number; days_on_lot: number; capital: number; monthly_burn: number;
  action: { kind: "wholesale" | "dealer_trade" | "hold" | "markdown"; store: string | null };
}
/** One decision on the Inventory page's action queue; `id` changes when the recommendation does. */
interface ActionBase { id: string; vehicle: string; qty: number; urgent: boolean }
export type StockAction =
  | (ActionBase & {
      kind: "order"; stores: { dealer: string | null; qty: number; capital_needed: number }[]; gross_at_risk: number; capital_needed: number;
      on_hand: number; inbound: number; net_days_supply: number | null; lead_days: number; monthly_demand: number;
    })
  | (ActionBase & {
      kind: "transfer"; from_dealer: string | null; from_on_hand: number; from_monthly_demand: number; from_days_supply: number | null;
      to_dealer: string | null; to_on_hand: number; to_inbound: number; to_monthly_demand: number; to_days_supply: number; gross_protected: number;
    })
  | (ActionBase & { kind: "defer"; on_hand: number; net_days_supply: number | null; monthly_demand: number; not_selling: boolean; capital_avoided: number })
  | (ActionBase & {
      kind: "clear"; capital_tied: number; carry_per_month: number; not_selling: boolean; aged_units: number; on_hand: number;
      net_days_supply: number | null; monthly_demand: number;
    });
export interface StockActionsSummary {
  total: number; order: number; transfer: number; defer: number; clear: number;
  gross_at_risk: number; gross_protected_by_moves: number; capital_free: number; carry_per_month: number;
}
export interface StockPlanStoreLine {
  vehicle: string; vehicle_id: string; dealer: string | null; on_hand: number; inbound: number; monthly_demand: number;
  net_days_supply: number | null; lead_days: number; qty: number; gross_at_risk: number; capital_needed: number;
}
export interface StockPlan {
  status: "ok" | "no_inventory" | "no_demand_data";
  actions?: StockAction[];
  actions_summary?: StockActionsSummary;
  /** Approved actions the plan above already reflects (as they were recommended), and the plan's figures without them. */
  committed?: StockAction[];
  before?: { summary: NonNullable<StockPlan["summary"]>; actions_summary: StockActionsSummary } | null;
  /** The Order list split by store: same vehicles, same rule, quantities that add up to the plan. */
  by_store?: StockPlanStoreLine[];
  by_store_total?: number;
  order?: StockPlanLine[];
  reduce?: StockPlanLine[];
  hold_count?: number;
  lines?: number;
  summary?: { order_lines: number; order_units: number; order_capital: number; gross_at_risk: number; reduce_lines: number; reduce_units: number; capital_tied: number; carry_per_month: number };
  pipeline_covered?: { lines: number; inbound_units: number };
  demand_source?: "inventory_forecast" | "recent_sales" | "none";
  aged?: { days: number; units: number; capital: number; burn_per_month: number; lines: AgedLine[] };
  freshness?: { as_of: string; age_days: number; stale: boolean } | null;
  demand_scale?: number;
  demand_scale_status?: "applied" | "no_forecast" | "no_demand" | "out_of_range";
  assumptions?: { floorplan_apr_pct: number; target_days_supply: number; gross_margin_pct: number; supplied: string[] };
  forecast?: { next_month: number | null; method: string | null; typical_error_pct: number | null; status: string | null };
}

/* ── Inventory ─────────────────────────────────────────────────────────────────────────────────────────────── */
export interface StockHealth {
  status: "ok" | "no_inventory";
  kpis?: {
    units: number;
    in_transit: number;
    on_order: number;
    net_days_supply: number;
    healthy_low: number;
    healthy_high: number;
    cost_value: number;
    carry_per_month: number;
    floorplan_per_month: number;
    aged_days: number;
    aged_units: number;
    aged_capital: number;
    aged_burn_per_month: number;
  };
  coverage?: { on_hand: number; with_pipeline: number; demand: { days: number; units: number }[] } | null;
  demand?: { source: "inventory_forecast" | "recent_sales" | "none"; scale: number; status: string; months: number[] | null };
  /** How many approved stock-plan actions the figures above already reflect. */
  committed?: number;
  thresholds?: number[];
}

/* ── Market sentiment ──────────────────────────────────────────────────────────────────────────────────────── */
export interface Article {
  title: string | null;
  url: string | null;
  domain: string | null;
  published_date: string | null;
  theme: string | null;
  demand_direction: "up" | "down" | "neutral" | null;
  demand_change_pct: number | null;
  impact_score: number | null;
  affected_category: string | null;
  signal_summary: string | null;
}
export interface SentimentOverview {
  stats: {
    net_demand_signal_pct: number;
    total_articles: number;
    segment_changes?: Record<string, number>;
    mode?: string;
  };
  articles: Article[];
  monthly_runrate: number;
  timespans: Record<string, string>;
}
export interface PipelineStatus {
  fetch?: { fetched_from_gdelt?: number; inserted?: number; source?: string };
  analyze?: { articles_found?: number };
  summarize?: { rows_computed?: number };
  errors?: string[];
  mode?: string;
}
export interface ForecastCheck {
  status: "ok" | "baseline_failed";
  message?: string;
  rows?: { x: string; actual: number | null; standard: number; news_aware: number | null }[];
  forecast_starts?: string | null;
}
