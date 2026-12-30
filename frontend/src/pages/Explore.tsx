import { useState, type ReactNode } from "react";

import { Link } from "react-router-dom";

import type { BreakdownResponse, BreakdownRow } from "../api";
import { Card, Delta, Empty, ErrorBox, Loading, PageHead, Segmented } from "../components/bits";
import { FilterBar, PillSelect } from "../components/FilterBar";
import { Icon } from "../components/Icon";
import { useApp } from "../context";
import { dimension, DIMENSION_GROUPS, dimensionLabel, filterValueLabel, nextDimension, rememberLabel } from "../dimensions";
import { columnValue, faNumber, faRange, pickMoneyScale } from "../format";
import { useApi, useFilters, useUrlOption } from "../hooks";
import { downloadCsv, searchable } from "../lists";
import { InvoiceLines } from "./InvoiceLines";
import { Matrix } from "./Matrix";

const QUICK = ["target_unit", "product_group", "agent", "customer", "city"];
const COLUMNS = ["net_ex_tax", "qty_area", "discount_pct", "return_ratio", "invoice_count", "customer_count"];
const PAGE = 50;
const SEARCH_FROM = 10; // a shorter list is quicker to read than to search


/** The path taken so far: every step narrows the list, and any earlier step can be reopened. */
function Trail({ by }: { by: string }) {
  const { options } = useApp();
  const { filters, update, search } = useFilters();
  // URL parameters keep the order in which they were added, which is the order of the steps.
  const steps = [...search.keys()].filter((k) => filters[k] && dimension(k));
  if (steps.length === 0) return null;
  const reopen = (index: number) =>
    update({ ...Object.fromEntries(steps.slice(index).map((k) => [k, null])), by: steps[index], limit: null });
  return (
    <nav className="trail" aria-label="مسیر">
      <button type="button" className="link-btn" onClick={() => reopen(0)}>همه</button>
      {steps.map((k, i) => (
        <span key={k}>
          <Icon name="chevron" size={14} />
          {i < steps.length - 1
            ? <button type="button" className="link-btn" onClick={() => reopen(i + 1)}><small>{dimensionLabel(k)}</small> {filterValueLabel(k, filters[k], options)}</button>
            : <b><small>{dimensionLabel(k)}</small> {filterValueLabel(k, filters[k], options)}</b>}
        </span>
      ))}
      <span><Icon name="chevron" size={14} /><span className="muted">به تفکیک {dimensionLabel(by)}</span></span>
    </nav>
  );
}

type View = "list" | "matrix" | "lines";
const VIEWS: { value: View; label: string }[] = [
  { value: "list", label: "فهرست" },
  { value: "matrix", label: "جدول دوبعدی" },
  { value: "lines", label: "ریز فاکتورها" },
];

/** Three ways to look at the same filtered sales; the filters stay when the view changes. */
export function Explore() {
  const { search, update } = useFilters();
  const view = (VIEWS.find((v) => v.value === search.get("view"))?.value ?? "list") as View;
  const switcher = (
    <Segmented label="نوع نمایش" value={view} options={VIEWS}
      onChange={(v) => update({ view: v === "list" ? null : v, by: null, sort: null, limit: null, page: null })} />
  );
  if (view === "matrix") return <Matrix switcher={switcher} />;
  if (view === "lines") return <InvoiceLines switcher={switcher} />;
  return <List switcher={switcher} />;
}

function List({ switcher }: { switcher: ReactNode }) {
  const { metrics, can } = useApp();
  const { filters, update } = useFilters();
  const [by] = useUrlOption("by", "target_unit");
  const [sortMetric, setSort] = useUrlOption("sort", "net_ex_tax");
  const [limitText, setLimit] = useUrlOption("limit", String(PAGE));
  const [query, setQuery] = useState("");
  const limit = Number(limitText) || PAGE;
  const others = COLUMNS.filter((c) => c !== sortMetric && !(by === "customer" && c === "customer_count")); // always 1 per customer
  const columns = [sortMetric, ...others];
  const data = useApi<BreakdownResponse>("breakdown/", { ...filters, by, metrics: columns.join(",") });
  const label = dimensionLabel(by);
  const next = nextDimension(by, filters);
  const all = data.data?.rows ?? [];
  const showSearch = all.length > SEARCH_FROM;
  const wanted = showSearch ? searchable(query.trim()) : "";
  const rows = wanted ? all.filter((r) => searchable(r.label).includes(wanted)) : all;
  const scale = pickMoneyScale(all.map((r) => r.values.net_ex_tax));
  const sortDef = metrics[sortMetric];
  const hasShare = sortDef?.unit !== "pct"; // a share of a percentage means nothing
  const columnMax = Object.fromEntries(columns.map((c) => [c, Math.max(0, ...all.map((r) => Math.abs(r.values[c] ?? 0)))]));
  const cell = (value: number | null | undefined, metric: string) => columnValue(value, metrics[metric]?.unit ?? "count", scale, columnMax[metric]);

  function drill(row: BreakdownRow) {
    if (!row.filter || !next) return;
    for (const [k, v] of Object.entries(row.filter)) rememberLabel(k, v, row.label);
    setQuery("");
    // One URL update: the new filter and the next level together.
    update({ ...row.filter, by: next, limit: null });
  }

  function choose(value: string) {
    setQuery("");
    update({ by: value, limit: null });
  }

  const visible = rows.slice(0, limit);
  return (
    <>
      <PageHead title="تحلیل جزئیات">
        {data.data && <>{faRange(data.data.period.from, data.data.period.to)}، در مقایسه با {faRange(data.data.previous_period.from, data.data.previous_period.to)}</>}
      </PageHead>
      <FilterBar showChips={false} />
      <div className="view-row">
        {switcher}
        {can("customers") && filters.customer && !filters.customer.includes(",") && (
          <Link className="more" to={`/customers/${encodeURIComponent(filters.customer)}`}>پرونده این مشتری <Icon name="chevron" size={16} /></Link>
        )}
      </div>
      <Trail by={by} />
      <Card
        title={`به تفکیک ${label}`}
        unit={data.data ? `${faNumber(data.data.count)} ردیف؛ مبالغ به ${scale.label}` : undefined}
        actions={
          <button type="button" className="btn" disabled={!rows.length}
            onClick={() => downloadCsv(rows, [label, ...columns.map((c) => metrics[c]?.label ?? c), "سهم ٪", "تغییر ٪"],
              (r) => [r.label, ...columns.map((c) => r.values[c]), r.share_pct, r.change_pct[sortMetric]], `breakdown-${by}.csv`)}>
            <Icon name="download" size={18} /> خروجی اکسل
          </button>
        }
      >
        <div className="list-tools">
          <div className="status-chips" role="group" aria-label="تفکیک بر اساس">
            {QUICK.map((d) => <button key={d} type="button" aria-pressed={by === d} onClick={() => choose(d)}>{dimensionLabel(d)}</button>)}
            <PillSelect label="تفکیک دیگر" value={QUICK.includes(by) ? "" : by} active={!QUICK.includes(by)} onChange={(v) => v && choose(v)}>
              <option value="">انتخاب کنید</option>
              {DIMENSION_GROUPS.map((g) => (
                <optgroup key={g.label} label={g.label}>
                  {g.items.filter((d) => !QUICK.includes(d.value)).map((d) => <option key={d.value} value={d.value}>{d.label}</option>)}
                </optgroup>
              ))}
            </PillSelect>
          </div>
          {showSearch && (
            <label className="search">
              <Icon name="search" size={18} />
              <span className="visually-hidden">جستجو در {label}</span>
              <input id="row-search" type="search" value={query} placeholder={`جستجوی ${label}`} onChange={(e) => setQuery(e.target.value)} />
            </label>
          )}
        </div>
        {next && all.length > 0 && <p className="muted small">روی نام هر ردیف بزنید تا {dimensionLabel(next)} آن را ببینید. برای مرتب‌سازی، روی عنوان ستون بزنید.</p>}
        {data.error && <ErrorBox message={data.error} />}
        {data.loading ? <Loading height={360} /> : all.length === 0 ? !data.error && <Empty>برای این فیلترها فروشی ثبت نشده است.</Empty>
          : rows.length === 0 ? <Empty>«{query}» در این فهرست پیدا نشد.</Empty> : (
          <div className="table-wrap">
            <table className="data sticky-name">
              <thead>
                <tr>
                  <th scope="col">{label}</th>
                  <th scope="col" className="num sorted" aria-sort="descending">{sortDef?.label ?? sortMetric} ▼</th>
                  <th scope="col" className="num">پارسال</th>
                  <th scope="col" className="num">تغییر</th>
                  {hasShare && <th scope="col" className="num">سهم</th>}
                  {others.map((c) => (
                    <th key={c} scope="col" className="num">
                      <button type="button" onClick={() => setSort(c)} title={`مرتب‌سازی بر اساس ${metrics[c]?.label ?? c}`}>{metrics[c]?.label ?? c}</button>
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {visible.map((row, i) => {
                  const clickable = !!row.filter && !!next;
                  const value = row.values[sortMetric] ?? 0;
                  return (
                    <tr key={row.label + i} className={clickable ? "clickable" : undefined} onClick={clickable ? () => drill(row) : undefined}>
                      <th scope="row">
                        {/* The row click is a convenience for the mouse; the button is the real control. */}
                        {clickable
                          ? <button type="button" onClick={(e) => { e.stopPropagation(); drill(row); }}>{row.label} <Icon name="chevron" size={14} /></button>
                          : <span>{row.label}</span>}
                        <span className="inline-bar"><i style={{ width: `${columnMax[sortMetric] ? (Math.abs(value) / columnMax[sortMetric]) * 100 : 0}%` }} /></span>
                      </th>
                      <td className="num main-value">{cell(row.values[sortMetric], sortMetric)}</td>
                      <td className="num muted">{cell(row.previous[sortMetric], sortMetric)}</td>
                      <td className="num"><Delta change={row.change_pct[sortMetric]} higherIsBetter={sortDef?.higher_is_better} /></td>
                      {hasShare && <td className="num">{columnValue(row.share_pct, "pct", scale, 0)}</td>}
                      {others.map((c) => <td key={c} className="num">{cell(row.values[c], c)}</td>)}
                    </tr>
                  );
                })}
              </tbody>
              {!wanted && data.data && (
                <tfoot>
                  <tr>
                    <th scope="row">کل</th>
                    <td className="num main-value">{cell(data.data.total[sortMetric], sortMetric)}</td>
                    <td /><td />{hasShare && <td />}
                    {others.map((c) => <td key={c} className="num">{cell(data.data!.total[c], c)}</td>)}
                  </tr>
                </tfoot>
              )}
            </table>
          </div>
        )}
        {rows.length > limit && (
          <button type="button" className="btn wide" onClick={() => setLimit(String(limit + PAGE))}>
            نمایش {faNumber(Math.min(PAGE, rows.length - limit))} ردیف دیگر (از {faNumber(rows.length)})
          </button>
        )}
      </Card>
    </>
  );
}
