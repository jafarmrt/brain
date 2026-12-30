// Helpers shared by the pages that show target attainment.
import type { TargetBlock, TargetCell, TargetOptions, TargetResult } from "./api";
import { Segmented, STATUS_LABEL } from "./components/bits";
import { PeriodPills, PillSelect } from "./components/FilterBar";
import { useApp } from "./context";
import { dimensionLabel } from "./dimensions";
import { faNumber, money, percent, pickMoneyScale, UNIT_LABEL, type MoneyScale } from "./format";
import { useFilters, useUrlOption } from "./hooks";

export type Measure = "amount" | "quantity";
export type TargetDim = "target_unit" | "product_group" | "agent" | "org";
export const TARGET_DIMS: TargetDim[] = ["target_unit", "product_group", "agent", "org"];

export const blockOf = (result: TargetResult, measure: Measure): TargetBlock | null =>
  measure === "amount" ? result.amount : result.quantity;

export function amountText(value: number | null | undefined, measure: Measure, scale: MoneyScale, unit: string): string {
  if (measure === "amount") return `${money(value, scale)} ${scale.label}`;
  return `${faNumber(value)} ${UNIT_LABEL[unit] ?? ""}`;
}

/** URL of the detail page narrowed to one target, keeping the current filters. */
export function detailSearch(result: TargetResult, dim: TargetDim, filters: Record<string, string>): string {
  const params = new URLSearchParams(filters);
  for (const [key, value] of Object.entries(result.filter)) params.set(key, String(value));
  params.set("by", dim === "product_group" ? "level2" : "product_group");
  return params.toString();
}

/** Why there is no target to show: people limited to a branch or unit see only their own, admins can enter them. */
export function NoTargets({ what }: { what: string }) {
  const { me } = useApp();
  if (me?.scope) return <>در بخش شما {what} ثبت نشده است.</>;
  return (
    <>
      برای این دوره {what} ثبت نشده است.
      {me?.can_admin && <> <a href="/admin/targets/target/">ثبت هدف در پنل مدیریت</a></>}
    </>
  );
}

/** Says when a target is not entered directly but added up from finer ones. */
export function derivedNote(result: TargetResult): string | null {
  if (!result.derived) return null;
  return result.derived_count ? `از جمع ${faNumber(result.derived_count)} هدف ریزتر` : "از جمع هدف‌های ریزتر";
}

/** Says how much was sold outside the target units, which the company's attainment leaves out. */
export function outsideNote(result: TargetResult): string | null {
  if (!result.outside_units) return null;
  const scale = pickMoneyScale([result.outside_units]);
  return `${money(result.outside_units, scale)} ${scale.label} فروش خارج از واحدهای هدف در این عدد نیست.`;
}

/** The same for the tables, which mix many scopes. */
export const UnitsOnlyNote = ({ shown }: { shown?: boolean }) =>
  shown ? <p className="muted small">فروشی که به هیچ واحد هدفی وصل نیست، در این صفحه حساب نشده است.</p> : null;

/** Only these filters mean something for a target; others stay in the URL for the other pages. */
export const targetFilters = (filters: Record<string, string>, extra: string[] = []) =>
  Object.fromEntries(Object.entries(filters).filter(([k]) => ["year", ...extra, ...TARGET_DIMS].includes(k)));

export const useMeasure = () => useUrlOption("measure", "amount") as [Measure, (v: string) => void];

/** Year, unit, group, agent and branch. A list offers only what has a target that year. */
export function TargetFilterBar({ options, dims = TARGET_DIMS, month }: { options?: TargetOptions; dims?: TargetDim[]; month?: string }) {
  const { filters, update } = useFilters();
  const [measure, setMeasure] = useMeasure();
  const active = TARGET_DIMS.some((d) => filters[d]);
  return (
    <form className="filterbar targets" onSubmit={(e) => e.preventDefault()} aria-label="فیلترها">
      <PeriodPills wholeYear={month} yearOnly={!month} />
      {dims.map((d) => {
        const list = options?.[d] ?? [];
        const value = filters[d] ?? "";
        if (!value && !list.length) return null;
        return (
          <PillSelect key={d} label={dimensionLabel(d)} value={value} active={!!value} onChange={(v) => update({ [d]: v })}>
            <option value="">همه</option>
            {value && !list.some((o) => String(o.value) === value) && <option value={value}>{options ? "بدون هدف" : "…"}</option>}
            {list.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
          </PillSelect>
        );
      })}
      <Segmented label="مبلغ یا مقدار" value={measure} onChange={setMeasure}
        options={[{ value: "amount", label: "مبلغ" }, { value: "quantity", label: "مقدار" }]} />
      {active && <button type="button" className="link-btn" onClick={() => update(Object.fromEntries(TARGET_DIMS.map((d) => [d, null])))}>پاک کردن فیلترها</button>}
    </form>
  );
}

// The shape says the same as the colour, for whoever cannot tell the colours apart.
const MARK: Record<TargetBlock["status"], string> = { ahead: "▲", close: "●", behind: "▼", no_data: "" };

/** Attainment (or pace) in a table cell, marked with where it stands against the plan. */
export function StatusValue({ cell, field = "attainment_pct" }: { cell: TargetCell | null | undefined; field?: "attainment_pct" | "pace_pct" }) {
  if (!cell || !cell.started || cell[field] === null) return <span className="muted">—</span>;
  return (
    <span className={`cell-status ${cell.status}`} title={STATUS_LABEL[cell.status]}>
      <i aria-hidden="true">{MARK[cell.status]}</i> {percent(cell[field], 0)}<span className="visually-hidden"> {STATUS_LABEL[cell.status]}</span>
    </span>
  );
}

/** The first line of a target table: how many are behind, and the furthest behind. Compared in sales missing, or in percent when the rows have different units. */
export function BehindLine({ what, rows }: { what: string; rows: { label: string; unit?: string; cell: Partial<TargetCell> | null }[] }) {
  const mixed = new Set(rows.map((r) => r.unit)).size > 1;
  const gap = ({ cell }: (typeof rows)[number]) => (mixed ? cell!.pace_pct! : cell!.actual! - cell!.expected_to_date!);
  const judged = rows.filter((r) => r.cell?.status && r.cell.status !== "no_data");
  const behind = judged.filter((r) => r.cell!.status === "behind")
    .sort((a, b) => gap(a) - gap(b));
  if (!judged.length) return null;
  if (!behind.length) return <>هیچ‌کدام از {faNumber(judged.length)} {what} عقب از برنامه نیست.</>;
  return (
    <>
      از {faNumber(judged.length)} {what}، <b>{faNumber(behind.length)}</b> مورد عقب از برنامه است. {mixed ? "عقب‌ترین‌ها" : "بیشترین کمبود مربوط به"} {behind.slice(0, 2).map((r, i) => (
        <span key={r.label}>{i > 0 && " و "}<b>{r.label}</b> ({percent(r.cell!.pace_pct, 0)} برنامه)</span>
      ))}{mixed ? " هستند" : " است"}.
    </>
  );
}

export function StatusLegend() {
  return (
    <div className="legend">
      {(["ahead", "close", "behind"] as const).map((s) => <span key={s} className={`cell-status ${s}`}><i aria-hidden="true">{MARK[s]}</i> {STATUS_LABEL[s]}</span>)}
    </div>
  );
}
