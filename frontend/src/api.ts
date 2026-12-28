// Typed client for the Django API (/api/…). Session cookie auth.

export type Params = Record<string, string | number | undefined | null>;

export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message);
  }
}

function query(params: Params = {}): string {
  const search = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value !== undefined && value !== null && value !== "") search.set(key, String(value));
  }
  const text = search.toString();
  return text ? `?${text}` : "";
}

export async function get<T>(path: string, params?: Params): Promise<T> {
  const response = await fetch(`/api/${path}${query(params)}`, {
    credentials: "same-origin",
    headers: { Accept: "application/json" },
  });
  if (response.status === 401 || response.status === 403) {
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

export interface Me { username: string; name: string; can_admin: boolean; orgs: string[] | null }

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
}

export interface AttainmentResponse { year: number; month: number | null; as_of: string; results: TargetResult[]; freshness: Freshness }

export interface DataQualityResponse {
  batch: null | {
    id: number; source: string; status: string; status_label: string; rows_read: number; rows_loaded: number;
    rows_rejected: number; finished_at: string | null; message: string;
  };
  issues: { severity: "error" | "warning" | "info"; code: string; message: string; count: number; samples: string[] }[];
}
