import { describe, expect, it } from "vitest";

import type { ChangeSplit, Effect } from "./api";
import { signedMoney } from "./format";
import { csvCell } from "./lists";
import { explainChange } from "./reasons";

const NONE: Record<Effect, number> = { quantity: 0, mix: 0, price: 0, new: 0, gone: 0, other: 0 };
function split(previous: number, effects: Partial<Record<Effect, number>>, price: number | null, quantity: number | null): ChangeSplit {
  const all = { ...NONE, ...effects };
  const change = Object.values(all).reduce((a, b) => a + b, 0);
  return { value: previous + change, previous, change, change_pct: previous ? (change / previous) * 100 : null, effects: all,
    price_change_pct: price, quantity_change_pct: quantity, comparable_pct: 100 };
}

describe("explainChange", () => {
  it("names the largest cause in the direction of the change", () => {
    expect(explainChange(split(100, { price: 30, quantity: 5 }, 30, 5)).title).toBe("رشد فروش بیشتر از بالا رفتن قیمت است");
    expect(explainChange(split(100, { price: 5, quantity: 20 }, 5, 20)).title).toContain("مقدار بیشتر");
    expect(explainChange(split(100, { gone: -40, price: 10 }, 10, 0)).title).toContain("دیگر فروش ندارند");
  });

  it("warns when only prices hide a fall in quantity", () => {
    const result = explainChange(split(100, { price: 40, quantity: -15 }, 47, -15));
    expect(result.title).toBe("فروش ریالی بیشتر شده، ولی مقدار فروش کمتر");
    expect(result.detail).toContain("۴۷٪ گران‌تر");
    expect(result.detail).toContain("۱۵٪ کمتر از پارسال");
  });

  it("does not look for a reason without a real change or a last year", () => {
    expect(explainChange(split(1000, { price: 5 }, 0.5, 0)).title).toBe("فروش تقریباً برابر پارسال است");
    expect(explainChange(split(0, { new: 50 }, null, null)).title).toContain("برای مقایسه نبود");
  });
});

describe("small helpers", () => {
  it("keeps the sign beside the number", () => {
    const scale = { divisor: 1e9, label: "" };
    expect(signedMoney(12e9, scale)).toBe("\u2066+۱۲\u2069");
    expect(signedMoney(-12e9, scale)).toBe("\u2066−۱۲\u2069");
    expect(signedMoney(0, scale)).toBe("۰");
  });

  it("exports names that look like formulas as text", () => {
    expect(csvCell("=1+1")).toBe("\"'=1+1\"");
    expect(csvCell(-5)).toBe('"-5"');
    expect(csvCell('a "b"')).toBe('"a ""b"""');
  });
});
