import { describe, expect, it } from "vitest";

import { changeDirection, changeText, columnValue, faDate, faDigits, faNumber, faRange, money, percent, pickMoneyScale, pickRowScale } from "./format";

describe("format", () => {
  it("uses Persian digits", () => {
    expect(faNumber(1234)).toBe("۱٬۲۳۴");
    expect(faDigits("1405/08/25")).toBe("۱۴۰۵/۰۸/۲۵");
    expect(faNumber(null)).toBe("—");
  });

  it("picks one money scale from the largest value", () => {
    expect(pickMoneyScale([56e12, 41e12]).label).toBe("هزار میلیارد ریال");
    expect(pickMoneyScale([3.2e9, 1e6]).label).toBe("میلیارد ریال");
    expect(pickMoneyScale([500]).label).toBe("ریال");
    expect(pickMoneyScale([null, undefined]).label).toBe("ریال");
  });

  it("formats money in the chosen scale", () => {
    const scale = pickMoneyScale([56e12]);
    expect(money(56.4e12, scale)).toBe("۵۶٫۴");
    expect(money(5.25e12, scale)).toBe("۵٫۲۵");
    expect(money(123e12, scale)).toBe("۱۲۳");
  });

  it("keeps the same decimals down a table column", () => {
    const scale = pickMoneyScale([12e12]);
    expect(columnValue(12e12, "rial", scale, 12e12)).toBe("۱۲٫۰۰");
    expect(columnValue(8.6e12, "rial", scale, 12e12)).toBe("۸٫۶۰");
    expect(columnValue(8.6e12, "rial", scale, 120e12)).toBe("۸٫۶");
    expect(columnValue(1, "pct", scale, 3)).toBe("۱٫۰٪");
    expect(columnValue(137184.4, "m2", scale, 137184.4)).toBe("۱۳۷٬۱۸۴");
    expect(columnValue(null, "rial", scale, 0)).toBe("—");
  });

  it("formats percentages and changes with an arrow", () => {
    expect(percent(12.345)).toBe("۱۲٫۳٪");
    expect(changeText(36.6)).toBe("▲ ۳۶٫۶٪");
    expect(changeText(-4.2)).toBe("▼ ۴٫۲٪");
    expect(changeText(0.01)).toBe("بدون تغییر");
    expect(changeText(null)).toBe("—");
  });

  it("writes Jalali dates and periods in words", () => {
    expect(faDate("1405/08/05")).toBe("۵ آبان ۱۴۰۵");
    expect(faRange("1405/01/01", "1405/08/25")).toBe("۱ فروردین تا ۲۵ آبان ۱۴۰۵");
    expect(faRange("1405/08/01", "1405/08/25")).toBe("۱ تا ۲۵ آبان ۱۴۰۵");
    expect(faRange("1404/12/20", "1405/01/10")).toBe("۲۰ اسفند ۱۴۰۴ تا ۱۰ فروردین ۱۴۰۵");
  });

  it("judges a change by whether higher is better", () => {
    expect(changeDirection(10, true)).toBe("good");
    expect(changeDirection(10, false)).toBe("bad");
    expect(changeDirection(-3, false)).toBe("good");
    expect(changeDirection(0.01, true)).toBe("flat");
  });
});

describe("pickRowScale", () => {
  it("is one step finer than the totals need", () => {
    expect(pickRowScale([56e12]).label).toBe("میلیارد ریال");
    expect(pickRowScale([0]).label).toBe("ریال");
  });
});
