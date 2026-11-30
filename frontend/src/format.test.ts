import { describe, expect, it } from "vitest";

import { changeDirection, changeText, faDigits, faNumber, money, percent, pickMoneyScale } from "./format";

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

  it("formats percentages and changes with an arrow and sign", () => {
    expect(percent(12.345)).toBe("۱۲٫۳٪");
    expect(changeText(36.6)).toBe("▲ +۳۶٫۶٪");
    expect(changeText(-4.2)).toBe("▼ −۴٫۲٪");
    expect(changeText(null)).toBe("—");
  });

  it("judges a change by whether higher is better", () => {
    expect(changeDirection(10, true)).toBe("good");
    expect(changeDirection(10, false)).toBe("bad");
    expect(changeDirection(-3, false)).toBe("good");
    expect(changeDirection(0.01, true)).toBe("flat");
  });
});
