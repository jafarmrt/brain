// Helpers shared by the pages that show target attainment.
import type { TargetBlock, TargetResult } from "./api";
import { useApp } from "./context";
import { faNumber, money, UNIT_LABEL, type MoneyScale } from "./format";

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

/** Why there is no target to show: branch users cannot see company targets, admins can enter them. */
export function NoTargets({ what }: { what: string }) {
  const { me } = useApp();
  if (me?.orgs) return <>برای شعبه‌های شما {what} ثبت نشده است.</>;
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
