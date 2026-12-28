import { describe, expect, it } from "vitest";

import { filterValueLabel, nextDimension } from "./dimensions";

describe("dimensions", () => {
  it("drills to the next level", () => {
    expect(nextDimension("target_unit", {})).toBe("product_group");
    expect(nextDimension("customer_since", {})).toBeUndefined();
  });

  it("skips levels that are already filtered", () => {
    expect(nextDimension("target_unit", { product_group: "2" })).toBe("level2");
  });

  it("stops instead of looping when every level is filtered", () => {
    expect(nextDimension("customer", { product: "1" })).toBeUndefined();
    expect(nextDimension("product", { customer: "1" })).toBeUndefined();
  });

  it("never shows a bare id as a filter value", () => {
    expect(filterValueLabel("target_unit", "3", null)).toBe("…");
    expect(filterValueLabel("product", "1021", null)).toBe("کد ۱۰۲۱");
    expect(filterValueLabel("city", "تهران", null)).toBe("تهران");
  });
});
