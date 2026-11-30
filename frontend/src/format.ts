// Number formatting for a Persian UI: Persian digits, one money unit per view.

export const MONTHS = [
  "فروردین", "اردیبهشت", "خرداد", "تیر", "مرداد", "شهریور",
  "مهر", "آبان", "آذر", "دی", "بهمن", "اسفند",
];

const formatters = new Map<number, Intl.NumberFormat>();

export function faNumber(value: number | null | undefined, digits = 0): string {
  if (value === null || value === undefined || Number.isNaN(value)) return "—";
  let f = formatters.get(digits);
  if (!f) {
    f = new Intl.NumberFormat("fa-IR", { maximumFractionDigits: digits, minimumFractionDigits: 0 });
    formatters.set(digits, f);
  }
  return f.format(value);
}

/** Persian digits for an ID-like string such as a year or a Jalali date. */
export function faDigits(text: string | number): string {
  return String(text).replace(/\d/g, (d) => "۰۱۲۳۴۵۶۷۸۹"[Number(d)]);
}

export interface MoneyScale {
  divisor: number;
  label: string;
}

export const MONEY_SCALES: MoneyScale[] = [
  { divisor: 1e12, label: "هزار میلیارد ریال" },
  { divisor: 1e9, label: "میلیارد ریال" },
  { divisor: 1e6, label: "میلیون ریال" },
  { divisor: 1, label: "ریال" },
];

/** The one scale used for every money value on a view: the largest that keeps the biggest value ≥ 1. */
export function pickMoneyScale(values: Array<number | null | undefined>): MoneyScale {
  const max = Math.max(0, ...values.map((v) => Math.abs(v ?? 0)));
  return MONEY_SCALES.find((s) => max >= s.divisor) ?? MONEY_SCALES[MONEY_SCALES.length - 1];
}

export function money(value: number | null | undefined, scale: MoneyScale): string {
  if (value === null || value === undefined) return "—";
  const scaled = value / scale.divisor;
  const digits = Math.abs(scaled) >= 100 ? 0 : Math.abs(scaled) >= 10 ? 1 : 2;
  return faNumber(scaled, digits);
}

export function percent(value: number | null | undefined, digits = 1): string {
  if (value === null || value === undefined) return "—";
  return `${faNumber(value, digits)}٪`;
}

export const UNIT_LABEL: Record<string, string> = {
  rial: "ریال",
  pct: "٪",
  count: "",
  m2: "متر مربع",
  m: "متر",
  kg: "کیلوگرم",
  area: "متر مربع",
  length: "متر",
  weight: "کیلوگرم",
  volume: "گالن",
  other: "واحد",
};

/** Format a metric value with its unit; money uses the view's scale. */
export function metricValue(value: number | null | undefined, unit: string, scale: MoneyScale): { text: string; unit: string } {
  if (unit === "rial") return { text: money(value, scale), unit: scale.label };
  if (unit === "pct") return { text: percent(value), unit: "" };
  return { text: faNumber(value, unit === "count" ? 0 : 0), unit: UNIT_LABEL[unit] ?? "" };
}

export type Direction = "good" | "bad" | "flat";

/** Is a change good news? Depends on whether the metric is better when higher. */
export function changeDirection(change: number | null | undefined, higherIsBetter = true): Direction {
  if (change === null || change === undefined || Math.abs(change) < 0.05) return "flat";
  return (change > 0) === higherIsBetter ? "good" : "bad";
}

export function changeText(change: number | null | undefined): string {
  if (change === null || change === undefined) return "—";
  const arrow = change > 0 ? "▲" : change < 0 ? "▼" : "■";
  const sign = change > 0 ? "+" : change < 0 ? "−" : "";
  return `${arrow} ${sign}${percent(Math.abs(change))}`;
}
