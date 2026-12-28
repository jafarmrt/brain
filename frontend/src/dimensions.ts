// The ways sales can be split and narrowed: one list for filters, chips, breadcrumbs and drill-down.
import type { FilterOptions } from "./api";
import { faDigits } from "./format";

export interface Dimension { value: string; label: string; next?: string }

export const DIMENSION_GROUPS: { label: string; items: Dimension[] }[] = [
  {
    label: "سازمان فروش",
    items: [
      { value: "target_unit", label: "واحد فروش", next: "product_group" },
      { value: "org", label: "شعبه", next: "channel" },
      { value: "channel", label: "کانال", next: "section" },
      { value: "section", label: "بخش", next: "agent" },
      { value: "agent", label: "واسط فروش", next: "customer" },
    ],
  },
  {
    label: "کالا",
    items: [
      { value: "product_group", label: "گروه کالا", next: "level2" },
      { value: "level0", label: "سطح صفر", next: "level1" },
      { value: "level1", label: "سطح یک", next: "level2" },
      { value: "level2", label: "سطح دو", next: "level3" },
      { value: "level3", label: "سطح سه (برند)", next: "level4" },
      { value: "level4", label: "سطح چهار", next: "product" },
      { value: "product", label: "کالا", next: "customer" },
    ],
  },
  {
    label: "مشتری",
    items: [
      { value: "customer", label: "مشتری", next: "product" },
      { value: "city", label: "شهر", next: "customer" },
      { value: "customer_since", label: "سال معرفی مشتری" },
    ],
  },
];

export const DIMENSIONS = DIMENSION_GROUPS.flatMap((g) => g.items);
const BY_VALUE = new Map(DIMENSIONS.map((d) => [d.value, d]));

export const dimension = (value: string): Dimension | undefined => BY_VALUE.get(value);
export const dimensionLabel = (value: string): string => BY_VALUE.get(value)?.label ?? value;

/** The next level to split by, skipping levels that are already narrowed to one value. */
export function nextDimension(by: string, filters: Record<string, string>): string | undefined {
  const seen = new Set([by]);
  let next = BY_VALUE.get(by)?.next;
  while (next && (filters[next] || seen.has(next))) {
    if (seen.has(next)) return undefined;
    seen.add(next);
    next = BY_VALUE.get(next)?.next;
  }
  return next;
}

// Customer and product filters hold codes. The name is remembered when a row is opened, for this tab only.
const labelKey = (key: string, value: string) => `label:${key}:${value}`;

export function rememberLabel(key: string, value: string | number, label: string) {
  try {
    sessionStorage.setItem(labelKey(key, String(value)), label);
  } catch {
    /* storage unavailable */
  }
}

/** What to show for a filter value: the name, never a bare id. */
export function filterValueLabel(key: string, value: string, options: FilterOptions | null): string {
  if (key === "target_unit") return options?.target_units.find((u) => String(u.id) === value)?.name ?? "…";
  if (key === "product_group") return options?.product_groups.find((g) => String(g.id) === value)?.name ?? "…";
  if (key === "customer" || key === "product") {
    try {
      const known = sessionStorage.getItem(labelKey(key, value));
      if (known) return known;
    } catch {
      /* storage unavailable */
    }
    return `کد ${faDigits(value)}`;
  }
  return value;
}
