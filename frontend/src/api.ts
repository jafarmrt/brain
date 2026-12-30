// Typed client for the Django API (/api/…). Session cookie auth.

export type Params = Record<string, string | number | undefined | null>;

export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message);
  }
}

export function query(params: Params = {}): string {
  const search = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value !== undefined && value !== null && value !== "") search.set(key, String(value));
  }
  const text = search.toString();
  return text ? `?${text}` : "";
}

export function csrfToken(): string {
  return document.cookie.split("; ").find((c) => c.startsWith("csrftoken="))?.split("=")[1] ?? "";
}

export async function get<T>(path: string, params?: Params): Promise<T> {
  return read<T>(await fetch(`/api/${path}${query(params)}`, {
    credentials: "same-origin",
    headers: { Accept: "application/json" },
  }));
}

export async function post<T>(path: string): Promise<T> {
  return read<T>(await fetch(`/api/${path}`, {
    method: "POST",
    credentials: "same-origin",
    headers: { Accept: "application/json", "X-CSRFToken": csrfToken() },
  }));
}

async function read<T>(response: Response): Promise<T> {
  if (response.status === 401 || response.status === 403) {
    const refusal = await response.json().catch(() => null);
    // Logged in, but an administrator has not opened this page: logging in again would not help.
    if (refusal?.code === "no_access") throw new ApiError(response.status, refusal.detail);
    const next = encodeURIComponent(window.location.pathname + window.location.search);
    window.location.href = `/accounts/login/?next=${next}`;
    throw new ApiError(response.status, "نیاز به ورود");
  }
  if (!response.ok) {
    let message = `خطای ${response.status}`;
    try {
      const body = await response.json();
      if (Array.isArray(body)) message = body.join("، ");
      else if (body?.detail) message = body.detail;
    } catch {
      /* not JSON */
    }
    throw new ApiError(response.status, message);
  }
  return response.json() as Promise<T>;
}

// ---------- Response types ----------

/** The pages an administrator opens per person (core/access.py). */
export type PageKey = "overview" | "targets" | "why" | "customers" | "trend" | "explore" | "rfm" | "receivables" | "inventory" | "quality";

export interface Me {
  username: string; name: string; can_admin: boolean;
  /** Names of the branches and units this person is limited to; null when there is no limit. */
  scope: string[] | null;
  company_target: boolean; pages: PageKey[];
}

export interface MetricDef {
  name: string; label: string; label_en: string; unit: string; description: string; higher_is_better: boolean;
}

export interface Freshness { last_import: string | null; latest_data_date: string }

export interface FilterOptions {
  years: number[];
  months: { value: number; label: string }[];
  sales_orgs: { org: string; channel: string; section: string }[];
  target_units: { id: number; name: string }[];
  product_groups: { id: number; name: string }[];
  level0: string[];
  freshness: Freshness;
}

export interface PeriodRange { from: string; to: string }

export interface KpiValue { value: number | null; previous: number | null; change_pct: number | null }

export interface KpiResponse {
  period: PeriodRange; previous_period: PeriodRange;
  values: Record<string, KpiValue>;
  warnings: { code: string; message: string }[];
  freshness: Freshness;
}

export interface BreakdownRow {
  key: Record<string, string | number | null>;
  label: string;
  filter: Record<string, string | number> | null;
  values: Record<string, number | null>;
  previous: Record<string, number | null>;
  change_pct: Record<string, number | null>;
  share_pct: number | null;
}

export interface BreakdownResponse {
  period: PeriodRange; previous_period: PeriodRange; by: string[]; metrics: string[];
  total: Record<string, number | null>; count: number; rows: BreakdownRow[];
}

export interface SeriesRow { year: number; month: number; [metric: string]: number | null }

/** A named part of an analysis with its explanation (metrics/definitions.py). */
export interface Term { name: string; label: string; description: string }

export type Effect = "quantity" | "mix" | "price" | "new" | "gone" | "other";

export interface ChangeSplit {
  value: number; previous: number; change: number; change_pct: number | null; effects: Record<Effect, number>;
  /** Of goods sold in both periods. */
  price_change_pct: number | null; quantity_change_pct: number | null; comparable_pct: number | null;
}

export interface DriversResponse {
  period: PeriodRange; previous_period: PeriodRange; by: string; compare: string; definitions: Term[];
  total: ChangeSplit; count: number; rows: (ChangeSplit & { label: string; filter: Record<string, string | number> | null })[];
}

export interface Mover {
  label: string; filter: Record<string, string | number> | null; value: number; previous: number; change: number; change_pct: number | null;
}
export interface MoverSide { count: number; total: number; rows: Mover[] }
export interface MoversResponse { period: PeriodRange; previous_period: PeriodRange; by: string; up: MoverSide; down: MoverSide }

export interface CustomerRules { overdue_factor: number; overdue_min_days: number; overdue_min_purchases: number; lost_days: number }

export interface CustomerRow {
  code: string; name: string; city: string; agent: string | null; last: string; days_since: number;
  interval_days: number | null; year_amount: number;
}

export interface CustomersResponse {
  as_of: string; from: string; status: string; rules: CustomerRules;
  statuses: (Term & { count: number; amount: number })[];
  agents: { agent: string | null; label: string; overdue: number; lost: number; customers: number; amount: number }[];
  count: number; rows: CustomerRow[];
}

export interface CustomerProfile {
  code: string; name: string; city: string; since_year: number | null; agent: string | null; status: Term;
  as_of: string; first: string; last: string; days_since: number; interval_days: number | null; year_amount: number;
  rules: CustomerRules; metrics: string[]; total: Record<string, number | null>;
  years: { year: number; values: Record<string, number | null> }[];
}

export interface RfmRow {
  code: string; name: string; city: string; agent: string | null; segment: string; score: string;
  last: string; days_since: number; frequency: number; monetary: number | null; amount: number;
}

export interface RfmResponse {
  as_of: string; from: string | null; method: "standard" | "report"; years: number;
  /** Recency, frequency and monetary value, in that order. */
  measures: Term[]; limits: { recency: string[]; frequency: number[]; monetary: number[] };
  scored: number; customers: number; amount: number; watch: { count: number; amount: number; segments: string[] };
  segments: (Term & { action: string; count: number; amount: number; count_pct: number | null; amount_pct: number | null })[];
  segment: string | null; count: number; rows: RfmRow[];
}

export interface DebtRow {
  code: string; name: string; agent: string | null; balance: number; share_pct: number; running_pct: number; known: boolean;
  /** Estimated from the invoices; `unexplained` when the balance is more than all of them. */
  oldest_days: number | null; unexplained: boolean; old_amount: number;
  last: string | null; days_since: number | null; year_amount: number;
}

/** `as_of` is null until the first file is loaded; then nothing else is there. */
export interface ReceivablesResponse {
  as_of: string | null; side: "debit" | "credit"; limited: boolean; old_days: number;
  owed: number; credit: number; net: number; old_amount: number; old_pct: number | null; collection_days: number | null;
  debtors: number; creditors: number; ages: (Term & { amount: number; count: number })[];
  agents: { agent: string | null; label: string; count: number; owed: number; old: number; credit: number }[];
  agent_options: string[]; count: number; rows: DebtRow[];
}

export interface StockRow {
  code: string; name: string; spec: string; group: string; brand: string; status: string; qty: number; uom: string;
  qty_before: number | null; value: number | null; last_sale: string | null; last_in: string | null; days_since_sale: number | null;
}

/** `as_of` is null until the first file is loaded, or for someone who may not see stock (`limited`). */
export interface StockResponse {
  as_of: string | null; limited: boolean;
  /** False when the file holds only products that have not sold lately. */
  whole: boolean; status: string | null; rules: { stale_days: number; dead_days: number };
  value: number; products: number; empty: number; without_value: number; idle: { count: number; value: number; pct: number | null };
  statuses: (Term & { count: number; value: number })[]; by: string;
  groups: { label: string; filter: Record<string, string> | null; count: number; value: number; idle_value: number }[];
  count: number; rows: StockRow[];
}

export interface MatrixResponse {
  period: PeriodRange; metric: string; by: string; across: string; total: number | null; count: number;
  columns: { label: string; total: number | null }[]; hidden_columns: number;
  rows: { label: string; filter: Record<string, string | number> | null; total: number | null; cells: (number | null | undefined)[] }[];
}

export interface DailyResponse {
  year: number; month: number; to_day: number; total: number | null; previous: number | null; change_pct: number | null; previous_full: number;
  days: { day: number; weekday: string; value: number | null; running: number | null; running_previous: number }[];
}

export interface LinesResponse {
  period: PeriodRange; count: number; page: number; page_size: number; total: number | null;
  columns: { name: string; label: string; kind: "date" | "text" | "number" | "rial" }[];
  rows: (string | number | null)[][];
}

export interface TargetBlock {
  target: number; actual: number; attainment_pct: number | null; expected_to_date: number;
  pace_pct: number | null; forecast: number | null; forecast_pct: number | null; required_per_month: number | null;
  status: "ahead" | "close" | "behind" | "no_data";
}

export interface TargetResult {
  /** null when the target is rolled up from finer ones (then `derived` is true). */
  id: number | null; derived?: boolean; derived_count?: number; label: string; year: number; month: number | null;
  dimensions: { target_unit: string | null; product_group: string | null; org: string | null; agent: string | null };
  filter: Record<string, string | number>;
  as_of: string; days_left: number; expected_share_pct: number;
  pace_basis: "monthly_targets" | "seasonal" | "days";
  amount: TargetBlock | null; amount_vs_last_year_pct: number | null;
  quantity: TargetBlock | null; quantity_unit: string;
  /** Company only: sales of the period that belong to no target unit and are left out of `amount`. */
  outside_units: number | null;
}

export interface AttainmentResponse { year: number; month: number | null; as_of: string; results: TargetResult[]; freshness: Freshness }

/** One cell of a target table (targets/board.py). `started` is false for a period that has not begun. */
export interface TargetCell {
  target: number; actual: number; attainment_pct: number | null; expected_to_date: number; pace_pct: number | null;
  status: TargetBlock["status"]; started: boolean;
}

export type TargetOptions = Record<"target_unit" | "product_group" | "agent" | "org", { value: string | number; label: string }[]>;

interface TargetTable { year: number; as_of: string; measure: "amount" | "quantity"; options: TargetOptions;
  /** True when sales outside every target unit are left out. */
  units_only: boolean }

export interface TargetProgressResponse extends TargetTable {
  unit: string | null; basis: TargetResult["pace_basis"] | null;
  /** False when the year's target was spread over the months instead of entered per month. */
  entered_months: boolean | null; entered_total: number | null; total: TargetCell | null;
  months: { month: number; previous: number; /** 0 … 1 */ progress: number; own: TargetCell | null; running: TargetCell | null }[];
  years: (TargetCell & { year: number; complete: boolean })[];
}

export interface TargetGridRow {
  label: string; level: number; unit: string; filter: Record<string, string | number>;
  cells: (TargetCell | null)[]; total: TargetCell | null;
}

export interface TargetGridResponse extends TargetTable {
  rows_by: string[]; column: string; month: number | null; cumulative: boolean;
  columns: { value: string | number; label: string; unit: string | null }[];
  rows: TargetGridRow[]; total: { unit: string; cells: (TargetCell | null)[]; total: TargetCell | null } | null;
  /** Sales that belong to no row because their agent, group … has no target. */
  without_target: number | null;
}

type TargetSpan = Partial<TargetCell> & { actual: number };
export interface TargetReportRow {
  unit: string; filter: Record<string, string | number>; year_target: number | null;
  period: TargetSpan; period_previous: number; period_change_pct: number | null;
  month: TargetSpan; month_previous: number; month_change_pct: number | null;
}
export interface TargetReportResponse extends TargetTable {
  month: number; by: string; month_complete: boolean; rows: (TargetReportRow & { label: string })[]; total: TargetReportRow | null;
}

/** The Rahkaran connection (ingest/api.py). */
export interface SyncState {
  configured: boolean; worker_alive: boolean;
  running: null | { status: "pending" | "running"; since: string | null };
  last_success: string | null; last_error: string | null;
  can_refresh: boolean; reason: string; next_allowed_at: string | null;
  reconciliation: null | {
    checked_at: string | null; months: number;
    /** Differences are brain minus Rahkaran. */
    differing: { year: number; month: number; status: string; status_label: string; rows_diff: number; net_ex_tax_diff: number }[];
  };
}

export interface DataQualityResponse {
  batch: null | {
    id: number; source: string; status: string; status_label: string; rows_read: number; rows_loaded: number;
    rows_rejected: number; finished_at: string | null; message: string;
  };
  issues: { severity: "error" | "warning" | "info"; code: string; message: string; count: number; samples: string[] }[];
}
