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

/** For a page with both totals and single rows: one step finer than the totals need, so the rows stay readable. */
export function pickRowScale(totals: Array<number | null | undefined>): MoneyScale {
  return pickMoneyScale(totals.map((v) => (v ?? 0) / 1000));
}

export function money(value: number | null | undefined, scale: MoneyScale): string {
  if (value === null || value === undefined) return "—";
  const scaled = value / scale.divisor;
  const digits = Math.abs(scaled) >= 100 ? 0 : Math.abs(scaled) >= 10 ? 1 : 2;
  return faNumber(scaled, digits);
}

/**
 * One number of a table column. Every row gets the same number of decimals
 * (chosen from the column's largest value), so the digits line up.
 */
export function columnValue(value: number | null | undefined, unit: string, scale: MoneyScale, columnMax: number): string {
  if (value === null || value === undefined) return "—";
  const divisor = unit === "rial" ? scale.divisor : 1;
  const digits = unit === "pct" ? 1 : unit !== "rial" || divisor === 1 ? 0 : columnMax / divisor >= 100 ? 1 : 2;
  const text = new Intl.NumberFormat("fa-IR", { minimumFractionDigits: digits, maximumFractionDigits: digits }).format(value / divisor);
  return unit === "pct" ? `${text}٪` : text;
}

/** A change with its sign, isolated so the sign stays beside the number in Persian text. */
export function signed(text: string, value: number): string {
  const size = text.replace(/^[\u200e\u200f]*[-−]/, "");
  return value > 0 ? `\u2066+${size}\u2069` : value < 0 ? `\u2066−${size}\u2069` : size;
}

export function signedMoney(value: number, scale: MoneyScale): string {
  const text = money(Math.abs(value), scale);
  return text === faNumber(0) ? text : signed(text, value);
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

/** Arrow and size of a change. The arrow carries the direction, so there is no sign to get lost in RTL text. */
export function changeText(change: number | null | undefined): string {
  if (change === null || change === undefined) return "—";
  if (Math.abs(change) < 0.05) return "بدون تغییر";
  return `${change > 0 ? "▲" : "▼"} ${percent(Math.abs(change))}`;
}

function dateParts(date: string): { y: string; m: string; d: string } {
  const [y, m, d] = date.split("/").map(Number);
  return { y: faDigits(y), m: MONTHS[m - 1] ?? "", d: faDigits(d) };
}

/** "1405/08/25" → «۲۵ آبان ۱۴۰۵». */
export function faDate(date: string): string {
  const { y, m, d } = dateParts(date);
  return `${d} ${m} ${y}`;
}

/** An ISO time from the server, in words and in the reader's own time zone. */
export function faMoment(iso: string): string {
  return new Date(iso).toLocaleString("fa-IR", { dateStyle: "long", timeStyle: "short" });
}

/** A period in words, naming a month or a year once when both ends share it. */
export function faRange(from: string, to: string): string {
  const a = dateParts(from);
  const b = dateParts(to);
  if (a.y !== b.y) return `${faDate(from)} تا ${faDate(to)}`;
  if (a.m !== b.m) return `${a.d} ${a.m} تا ${faDate(to)}`;
  return a.d === b.d ? faDate(to) : `${a.d} تا ${faDate(to)}`;
}
