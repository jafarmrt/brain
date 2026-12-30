import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import type { TargetCell, TargetResult } from "./api";
import { BehindLine, outsideNote, StatusValue, targetFilters } from "./targets";

const cell = (actual: number, expected: number, status: TargetCell["status"]): TargetCell => ({
  target: 100, actual, attainment_pct: actual, expected_to_date: expected, pace_pct: (actual / expected) * 100, status, started: true,
});
const text = (node: React.ReactNode) => renderToStaticMarkup(<>{node}</>).replace(/<[^>]+>/g, "");

describe("target tables", () => {
  it("keeps only the filters a target can have", () => {
    expect(targetFilters({ year: "1405", month: "3", level2: "x", agent: "الف" })).toEqual({ year: "1405", agent: "الف" });
    expect(targetFilters({ month: "3" }, ["month"])).toEqual({ month: "3" });
  });

  it("names the row that misses most sales first, not the lowest percentage", () => {
    const line = text(<BehindLine what="واحد" rows={[
      { label: "کوچک", cell: cell(1, 5, "behind") }, { label: "بزرگ", cell: cell(500, 900, "behind") }, { label: "خوب", cell: cell(50, 50, "close") },
    ]} />);
    expect(line).toContain("از ۳ واحد، ۲ مورد");
    expect(line.indexOf("بزرگ")).toBeLessThan(line.indexOf("کوچک"));
  });

  it("does not compare sizes across different units", () => {
    const line = text(<BehindLine what="گروه" rows={[
      { label: "متری", unit: "length", cell: cell(500, 900, "behind") }, { label: "مترمربعی", unit: "area", cell: cell(1, 5, "behind") },
    ]} />);
    expect(line.indexOf("مترمربعی")).toBeLessThan(line.indexOf("متری ("));
  });

  it("says how much was sold outside the target units, and nothing when there is none", () => {
    expect(outsideNote({ outside_units: 5e9 } as TargetResult)).toContain("۵ میلیارد ریال فروش خارج از واحدهای هدف");
    expect(outsideNote({ outside_units: 0 } as TargetResult)).toBeNull();
    expect(outsideNote({ outside_units: null } as TargetResult)).toBeNull();
  });

  it("shows a dash, not zero, without a target or before the period starts", () => {
    expect(text(<StatusValue cell={null} />)).toBe("—");
    expect(text(<StatusValue cell={{ ...cell(0, 0, "no_data"), started: false }} />)).toBe("—");
    expect(text(<StatusValue cell={cell(40, 50, "behind")} />)).toContain("عقب از برنامه");
  });
});
