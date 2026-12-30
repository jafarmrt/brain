import type { ReactNode } from "react";

import type { TargetCell, TargetGridResponse } from "../api";
import { Card, Empty, ErrorBox, Loading, PageHead, Segmented } from "../components/bits";
import { PillSelect } from "../components/FilterBar";
import { Icon } from "../components/Icon";
import { dimensionLabel } from "../dimensions";
import { columnValue, faDate, faDigits, faNumber, MONTHS, pickMoneyScale, pickRowScale, UNIT_LABEL } from "../format";
import { useApi, useFilters, useUrlOption } from "../hooks";
import { downloadCsv, type Cell } from "../lists";
import { BehindLine, NoTargets, StatusLegend, StatusValue, TARGET_DIMS, TargetFilterBar, targetFilters, UnitsOnlyNote, useMeasure } from "../targets";

const ROWS = ["target_unit", "agent", "product_group", "org", "target_unit,agent", "target_unit,product_group", "agent,product_group"];
const rowsLabel = (rows: string) => rows.split(",").map(dimensionLabel).join(" و ");
type Show = "attainment" | "values" | "pace";

/** Targets in two directions: agent × product group, unit → agent × month, and so on. */
export function TargetGrid({ switcher }: { switcher: ReactNode }) {
  const { filters, update, search } = useFilters();
  const [measure] = useMeasure();
  const [rows, setRows] = useUrlOption("rows", "target_unit");
  const [column, setColumn] = useUrlOption("cols", "month");
  const [show, setShow] = useUrlOption("show", "attainment") as [Show, (v: string) => void];
  const [sum, setSum] = useUrlOption("sum", "");
  const byMonth = column === "month";
  const clash = rows.split(",").includes(column);
  const response = useApi<TargetGridResponse>(clash ? null : "targets/grid/", {
    ...targetFilters(filters, byMonth ? [] : ["month"]), measure, by: rows, across: column, cumulative: sum,
  });
  const d = clash ? null : response.data;
  const cells = d?.rows.flatMap((r) => [r.total, ...r.cells]).filter((c): c is TargetCell => !!c) ?? [];
  const hasCells = !!d?.rows.some((r) => r.cells.some(Boolean));
  const scale = pickRowScale([d?.total?.total?.target, ...cells.map((c) => c.target)]);
  const outside = pickMoneyScale([d?.without_target]);
  const max = Math.max(0, ...cells.map((c) => Math.max(c.target, c.actual)));
  const kind = measure === "amount" ? "rial" : "count";
  const value = (v: number) => columnValue(v, kind, scale, max);
  const year = faDigits(d?.year ?? "");
  const month = d?.month ? MONTHS[d.month - 1] : null;
  const period = month ? (d!.cumulative ? `از اول سال تا پایان ${month} ${year}` : `${month} ${year}`) : byMonth && sum ? `سال ${year}، هر ماه از اول سال جمع شده` : `سال ${year}`;
  const unitOf = (unit: string | null | undefined) => (measure === "quantity" && unit ? ` (${UNIT_LABEL[unit] ?? unit})` : "");

  const cell = (c: TargetCell | null) => {
    if (show === "attainment") return <StatusValue cell={c} />;
    if (show === "pace") return <StatusValue cell={c} field="pace_pct" />;
    if (!c) return <span className="muted">—</span>;
    return <span className="two-lines"><b>{c.started ? value(c.actual) : "—"}</b><small>{value(c.target)}</small></span>;
  };
  const csv = (r: { cells: (TargetCell | null)[]; total: TargetCell | null }): Cell[] =>
    [...r.cells, r.total].flatMap((c) => [c?.target ?? null, c?.started ? c.actual : null, c?.started ? c.attainment_pct : null]);
  const monthsView = (filter: Record<string, string | number>) => {
    // Switches the view and narrows it in one step, so "back" returns to the table.
    const clear = Object.fromEntries(TARGET_DIMS.map((k) => [k, filters[k] ?? null]));
    update({ ...clear, ...filter, view: "months" });
  };

  return (
    <>
      <PageHead title="هدف و عملکرد">{d && <>{period}، داده تا {faDate(d.as_of)}</>}</PageHead>
      <TargetFilterBar options={d?.options} month={byMonth ? undefined : "هدف سالانه"} />
      {switcher}
      <Card title={`${measure === "amount" ? "هدف مبلغی" : "هدف مقداری"} به تفکیک ${rowsLabel(rows)} و ${byMonth ? "ماه" : dimensionLabel(column)}`}
        unit={show !== "values" ? "درصد" : measure === "amount" ? scale.label : "مقدار، هر گروه کالا با واحد خودش"}
        actions={
          <button type="button" className="btn" disabled={!hasCells || response.loading} onClick={() => d && downloadCsv(
            [...d.rows.map((r) => ({ ...r, name: `${r.level ? "   " : ""}${r.label}` })), ...(d.total ? [{ ...d.total, name: "کل" }] : [])],
            [rowsLabel(rows), ...[...d.columns.map((c) => c.label), "کل"].flatMap((c) => [`${c}: هدف`, `${c}: فروش`, `${c}: درصد تحقق`])],
            (r) => [r.name, ...csv(r)], `targets-${rows.replace(",", "-")}-${column}-${d.year}.csv`)}>
            <Icon name="download" size={18} /> خروجی اکسل
          </button>}>
        <div className="list-tools">
          <div className="status-chips">
            <PillSelect label="سطرها" value={rows} onChange={setRows}>
              {ROWS.filter((r) => !r.split(",").includes(column)).map((r) => <option key={r} value={r}>{rowsLabel(r)}</option>)}
            </PillSelect>
            <PillSelect label="ستون‌ها" value={column} onChange={setColumn}>
              <option value="month">ماه</option>
              {TARGET_DIMS.filter((c) => !rows.split(",").includes(c)).map((c) => <option key={c} value={c}>{dimensionLabel(c)}</option>)}
            </PillSelect>
            {(byMonth || filters.month) && (
              <PillSelect label="دوره" value={sum} onChange={setSum}>
                <option value="">{byMonth ? "هر ماه جدا" : "فقط همان ماه"}</option>
                <option value="1">{byMonth ? "از اول سال تا هر ماه" : "از اول سال تا پایان ماه"}</option>
              </PillSelect>
            )}
          </div>
          <Segmented label="عدد جدول" value={show} onChange={setShow} options={[
            { value: "attainment", label: "درصد تحقق" }, { value: "pace", label: "نسبت به برنامه" }, { value: "values", label: "فروش و هدف" }]} />
        </div>
        {hasCells && d && <p className="lead-text"><BehindLine what={dimensionLabel(rows.split(",")[0])} rows={d.rows.filter((r) => r.level === 0).map((r) => ({ label: r.label, unit: measure === "quantity" ? r.unit : undefined, cell: r.total }))} /></p>}
        {show === "values" ? <p className="muted small">عدد بالا فروش است و عدد پایین هدف.</p> : <StatusLegend />}
        {response.error && !clash && <ErrorBox message={response.error} />}
        {clash ? <Empty>سطر و ستون جدول باید متفاوت باشند.</Empty> : response.loading ? <Loading height={360} /> : d && (!hasCells ? (
          <Empty><NoTargets what={`هدفی به تفکیک ${rowsLabel(rows)} و ${byMonth ? "ماه" : dimensionLabel(column)}`} /><br />ترکیب دیگری را امتحان کنید.</Empty>
        ) : (
          <>
            <div className="table-wrap">
              <table className="data sticky-name matrix">
                <thead><tr><th scope="col">{rowsLabel(rows)}</th>
                  {d.columns.map((c) => <th key={c.value} scope="col" className="num">{c.label}{unitOf(c.unit)}</th>)}
                  <th scope="col" className="num">{month && !d.cumulative ? "کل ماه" : month ? "کل دوره" : "کل سال"}{!d.rows_by.includes("product_group") && unitOf(d.total?.unit)}</th></tr></thead>
                <tbody>
                  {d.rows.map((r, i) => (
                    <tr key={`${r.label}-${i}`} className={d.rows_by.length > 1 ? `level-${r.level}` : undefined}>
                      <th scope="row"><button type="button" onClick={() => monthsView(r.filter)} title="ماه به ماه">{r.label}{d.rows_by[r.level] === "product_group" && unitOf(r.unit)} <Icon name="chevron" size={14} /></button></th>
                      {r.cells.map((c, j) => <td key={j} className="num">{cell(c)}</td>)}
                      <td className="num main-value">{cell(r.total)}</td>
                    </tr>
                  ))}
                </tbody>
                {d.total && <tfoot><tr><th scope="row">کل{unitOf(d.total.unit)}</th>{d.total.cells.map((c, j) => <td key={j} className="num">{cell(c)}</td>)}<td className="num">{cell(d.total.total)}</td></tr></tfoot>}
              </table>
            </div>
            <p className="muted small">
              {measure === "quantity" && column === "product_group" && d.total && `ستون آخر فقط گروه‌هایی را جمع می‌زند که با ${UNIT_LABEL[d.total.unit]} فروخته می‌شوند. `}
              خط تیره یعنی برای آن خانه هدفی ثبت نشده یا دوره‌اش هنوز شروع نشده است.
              {show === "pace" ? " ۱۰۰٪ یعنی فروش تا امروز درست به اندازه برنامه بوده است." : " رنگ‌ها فروش را با برنامه تا امروز می‌سنجند، نه با کل هدف دوره."}
              {!byMonth && !month && " درصد تحقق نسبت به هدف کل سال است."}
              {" "}برنامه از هدف ماهانه یا الگوی فصلی فروش هر خانه می‌آید؛ برای ترکیب‌های کم‌فروش تقریبی است.
              {(d.without_target ?? 0) > 0 && ` ${columnValue(d.without_target, "rial", outside, d.without_target!)} ${outside.label} از فروش فقط در ردیف «کل» آمده است، چون «${rowsLabel(rows.split(",")[0])}» آن هدف ندارد.`}
            </p>
            <UnitsOnlyNote shown={d.units_only && !filters.target_unit} />
          </>
        ))}
      </Card>
      {search.get("rows") && d && <p className="visually-hidden" role="status">{faNumber(d.rows.length)} سطر</p>}
    </>
  );
}
