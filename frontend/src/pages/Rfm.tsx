import type { CSSProperties } from "react";

import type { RfmResponse, RfmRow } from "../api";
import { Card, ErrorBox, Loading, PageHead } from "../components/bits";
import { FilterBar } from "../components/FilterBar";
import { LongList } from "../components/LongList";
import { PageLink } from "../components/PageLink";
import { columnValue, faDate, faDigits, faNumber, faRange, money, percent, pickRowScale } from "../format";
import { useApi, useFilters, useUrlOption } from "../hooks";

const ALL = "all";

const width = (value: number | null, largest: number): CSSProperties => ({ width: largest > 0 ? `${Math.max(0, ((value ?? 0) / largest) * 100)}%` : 0 });

/** How the scores came about: the four limits between the fifths, in the units of each measure. */
function Scores({ data }: { data: RfmResponse }) {
  const ranges = (limits: (string | number)[], text: (v: string | number) => string) =>
    [5, 4, 3, 2, 1].map((score) => {
      const over = limits[score - 2];
      const upTo = limits[score - 1];
      if (over !== undefined && over === upTo) return "—"; // everyone in this fifth has the same value as the one below
      if (over === undefined) return `تا ${text(upTo)}`;
      return upTo === undefined ? `بیش از ${text(over)}` : `${text(over)} تا ${text(upTo)}`;
    });
  const scale = pickRowScale([Number(data.limits.monetary[3] ?? 0) * 1000]);
  const columns = [
    ranges(data.limits.recency, (v) => faDate(String(v))).map((t) => t.replace("بیش از", "پس از")),
    ranges(data.limits.frequency, (v) => faNumber(Number(v), 1)),
    ranges(data.limits.monetary, (v) => `${money(Number(v), scale)} ${scale.label}`),
  ];
  return (
    <details className="card">
      <summary>امتیازها چطور حساب می‌شوند؟</summary>
      <p className="lead-text">
        {data.method === "standard"
          ? `خریدهای ${faNumber(data.years)} سال اخیر حساب می‌شود. مشتری‌ها در هر معیار به پنج دسته تقریباً برابر تقسیم می‌شوند و بهترین دسته ۵ می‌گیرد.`
          : "روش گزارش Power BI: همه سال‌ها، همه قلم‌ها (خدمات و برگشتی هم) و میانگین قیمت هر واحد به‌جای جمع خرید."}
        {" "}سه امتیاز کنار هم (تازگی، تعداد، مبلغ) بخش مشتری را تعیین می‌کند. فیلترها فقط مشتری‌ها را انتخاب می‌کنند و امتیاز کسی را عوض نمی‌کنند.
      </p>
      <div className="table-wrap">
        <table className="data">
          <thead><tr><th scope="col">امتیاز</th>{data.measures.map((m) => <th key={m.name} scope="col">{m.label}</th>)}</tr></thead>
          <tbody>
            {[5, 4, 3, 2, 1].map((score, i) => (
              <tr key={score}><th scope="row">{faNumber(score)}</th>{columns.map((c, j) => <td key={j}>{c[i]}</td>)}</tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="muted small">{data.measures.map((m) => `${m.label}: ${m.description}`).join(" ")} روش و تعداد سال‌ها در تنظیمات پنل مدیریت عوض می‌شود.</p>
    </details>
  );
}

export function Rfm() {
  const { filters, search } = useFilters();
  const [segment, setSegment] = useUrlOption("segment", "at_risk");
  const rfm = useApi<RfmResponse>("rfm/", { ...filters, segment: segment === ALL ? null : segment });
  const data = rfm.data;
  const scale = pickRowScale([data?.amount]);
  const chosen = data?.segments.find((s) => s.name === segment);
  const labels = Object.fromEntries((data?.segments ?? []).map((s) => [s.name, s.label]));
  const largestCount = Math.max(0, ...(data?.segments.map((s) => s.count) ?? []));
  const largestShare = Math.max(0, ...(data?.segments.map((s) => s.amount_pct ?? 0) ?? []));
  const largest = Math.max(0, ...(data?.rows.map((r) => Math.abs(r.amount)) ?? []));
  const watched = data?.segments.filter((s) => data.watch.segments.includes(s.name)).map((s) => `«${s.label}»`).join(" و ");
  const [, frequency] = data?.measures ?? [];

  return (
    <>
      <PageHead title="ارزش مشتریان (RFM)">
        {data && (data.from ? <>خریدهای {faRange(data.from, data.as_of)}</> : <>همه خریدها تا {faDate(data.as_of)}</>)}
      </PageHead>
      <FilterBar />
      {rfm.error && <ErrorBox message={rfm.error} />}
      <div className="stack">
        {!data && rfm.loading && <Loading height={420} />}
        {data && (
          <>
            <div className="verdict-line">
              <h2>{data.watch.count ? `${faNumber(data.watch.count)} مشتری خوب مدتی است برنگشته‌اند` : "هیچ مشتری خوبی در خطر از دست رفتن نیست"}</h2>
              {data.watch.count > 0 && <p className="muted">بخش‌های {watched}؛ در این دوره {money(data.watch.amount, scale)} {scale.label} خرید کرده‌اند.</p>}
            </div>
            <Card title="مشتری‌ها در یازده بخش" unit={`${faNumber(data.customers)} مشتری، از بهترین تا از دست رفته؛ روی هر بخش بزنید تا فهرستش بیاید`}>
              <div className="segments" role="group" aria-label="بخش‌های مشتریان">
                <div className="segment-head" aria-hidden="true"><span /><span>مشتری</span><span>سهم از خرید</span></div>
                {data.segments.map((s) => (
                  <button key={s.name} type="button" className={`segment${data.watch.segments.includes(s.name) ? " watch" : ""}`} aria-pressed={segment === s.name}
                    onClick={() => setSegment(s.name)}>
                    <span className="segment-name"><strong>{s.label}</strong><small>{s.description}</small></span>
                    <span className="segment-bar"><b>{faNumber(s.count)}</b><span className="bar"><i className="people" style={width(s.count, largestCount)} /></span></span>
                    <span className="segment-bar"><b>{percent(s.amount_pct, s.amount_pct !== null && s.amount_pct < 1 ? 1 : 0)}</b><span className="bar"><i style={width(s.amount_pct, largestShare)} /></span></span>
                  </button>
                ))}
              </div>
              {segment !== ALL && <button type="button" className="link-btn" onClick={() => setSegment(ALL)}>فهرست همه مشتری‌ها</button>}
            </Card>
            <LongList<RfmRow> title={chosen ? chosen.label : "همه مشتری‌ها"} loading={rfm.loading} rows={data.rows} noun="مشتری"
              unit={`${faNumber(data.count)} مشتری؛ مبالغ به ${scale.label}، از بزرگ‌ترین خریدار`} intro={chosen?.action}
              empty="در این بخش مشتری‌ای نیست." searchLabel="نام مشتری، واسط یا شهر" search={(r) => `${r.name} ${r.agent ?? ""} ${r.city} ${r.code}`}
              columns={[
                { label: "مشتری", cell: (r) => <PageLink page="customers" to={{ pathname: `/customers/${encodeURIComponent(r.code)}`, search: search.toString() }}>{r.name}</PageLink> },
                { label: "جمع خرید", num: true, main: true, cell: (r) => columnValue(r.amount, "rial", scale, largest) },
                { label: frequency.label, num: true, cell: (r) => faNumber(r.frequency) },
                { label: "روز از آخرین خرید", num: true, cell: (r) => faNumber(r.days_since) },
                ...(chosen ? [] : [{ label: "بخش", cell: (r: RfmRow) => labels[r.segment] }]),
                { label: "امتیاز", num: true, cell: (r) => faDigits(r.score) },
                { label: "واسط فروش", cell: (r) => r.agent ?? "نامشخص" },
                { label: "شهر", cell: (r) => r.city || "نامشخص" },
              ]}
              csv={{
                name: `rfm-${segment}`,
                header: ["کد مشتری", "مشتری", "بخش", "امتیاز RFM", "آخرین خرید", "روز از آخرین خرید", frequency.label, "جمع خرید (ریال)", "واسط فروش", "شهر"],
                cells: (r) => [r.code, r.name, labels[r.segment], r.score, r.last, r.days_since, r.frequency, r.amount, r.agent, r.city],
              }} />
            <Scores data={data} />
          </>
        )}
      </div>
    </>
  );
}
