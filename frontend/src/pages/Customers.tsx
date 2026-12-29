import { useState } from "react";
import { Link } from "react-router-dom";

import type { CustomerRow, CustomerRules, CustomersResponse } from "../api";
import { Card, Empty, ErrorBox, Loading, PageHead } from "../components/bits";
import { FilterBar } from "../components/FilterBar";
import { Icon } from "../components/Icon";
import { columnValue, faDate, faNumber, money, pickRowScale } from "../format";
import { useApi, useFilters, useUrlOption } from "../hooks";
import { downloadCsv, searchable } from "../lists";

const PAGE = 20;
const TITLE: Record<string, string> = {
  overdue: "این مشتری‌ها را پیگیری کنید", lost: "مشتریانی که از دست رفته‌اند", new: "مشتریان تازه", active: "مشتریان فعال",
};

/** What the status means with the limits set in the admin panel. */
function ruleText(status: string, rules: CustomerRules): string {
  if (status === "overdue") {
    return `هر مشتری با ریتم خرید خودش سنجیده می‌شود: بیش از ${faNumber(rules.overdue_factor, 1)} برابر فاصله معمول خریدهایش، و بیش از ${faNumber(rules.overdue_min_days)} روز، خرید نکرده است. مشتری با کمتر از ${faNumber(rules.overdue_min_purchases)} روز خرید این‌جا نمی‌آید.`;
  }
  if (status === "lost") return `در این دوره از ${faNumber(rules.lost_days)} روز بدون خرید گذشته‌اند.`;
  if (status === "new") return "نخستین خریدشان در همین دوره بوده است.";
  return "طبق ریتم معمول خودشان خرید می‌کنند، یا هنوز ریتم مشخصی ندارند.";
}

export function Customers() {
  const { filters, update, search } = useFilters();
  const [status, setStatus] = useUrlOption("status", "overdue");
  const [query, setQuery] = useState("");
  const [limit, setLimit] = useState(PAGE);
  const customers = useApi<CustomersResponse>("customers/", { ...filters, status });
  const data = customers.data;
  const scale = pickRowScale(data?.statuses.map((s) => s.amount) ?? []);
  const all = data?.rows ?? [];
  const wanted = searchable(query.trim());
  const rows = wanted ? all.filter((r) => searchable(`${r.name} ${r.agent ?? ""} ${r.city} ${r.code}`).includes(wanted)) : all;
  const largest = Math.max(0, ...all.map((r) => Math.abs(r.year_amount)));
  const overdue = data?.statuses.find((s) => s.name === "overdue");
  const shownAgents = data?.agents.filter((a) => a.overdue > 0) ?? [];

  const exportRows = () => downloadCsv<CustomerRow>(rows,
    ["کد مشتری", "مشتری", "واسط فروش", "شهر", "آخرین خرید", "روز از آخرین خرید", "فاصله معمول خرید (روز)", "خرید یک سال تا آخرین خرید (ریال)"],
    (r) => [r.code, r.name, r.agent, r.city, r.last, r.days_since, r.interval_days === null ? null : Math.round(r.interval_days), r.year_amount], `customers-${status}.csv`);

  return (
    <>
      <PageHead title="مشتریان">{data && <>وضعیت تا {faDate(data.as_of)}</>}</PageHead>
      <FilterBar />
      {customers.error && <ErrorBox message={customers.error} />}
      <div className="stack">
        {!data && customers.loading && <Loading height={420} />}
        {data && overdue && (
          <>
            <div className="verdict-line">
              <h2>{overdue.count ? `${faNumber(overdue.count)} مشتری بیش از معمولِ خودشان خرید نکرده‌اند` : "همه مشتریان طبق ریتم خودشان خرید می‌کنند"}</h2>
              {overdue.count > 0 && <p className="muted">در یک سالِ منتهی به آخرین خریدشان {money(overdue.amount, scale)} {scale.label} خرید کرده بودند.</p>}
            </div>
            <div className="grid kpis" role="group" aria-label="وضعیت مشتری">
              {data.statuses.map((s) => (
                <button key={s.name} type="button" className={`card kpi pick ${s.name}`} aria-pressed={status === s.name}
                  onClick={() => { setStatus(s.name); setLimit(PAGE); setQuery(""); }}>
                  <span className="label"><span><i className="dot" aria-hidden="true" /> {s.label}</span></span>
                  <span className="value">{faNumber(s.count)}<span className="u">مشتری</span></span>
                  <span className="prev">{money(s.amount, scale)} {scale.label}</span>
                </button>
              ))}
            </div>
            <Card title={TITLE[status]} unit={`${faNumber(data.count)} مشتری؛ مبالغ به ${scale.label}، از بزرگ‌ترین خریدار`}
              actions={<button type="button" className="btn" disabled={!rows.length} onClick={exportRows}><Icon name="download" size={18} /> خروجی اکسل</button>}>
              <div className="list-tools">
                <p className="muted small rule">{ruleText(status, data.rules)}</p>
                {all.length > 10 && (
                  <label className="search">
                    <Icon name="search" size={18} />
                    <span className="visually-hidden">جستجو در مشتریان</span>
                    <input type="search" value={query} placeholder="نام مشتری، واسط یا شهر" onChange={(e) => { setQuery(e.target.value); setLimit(PAGE); }} />
                  </label>
                )}
              </div>
              {customers.loading ? <Loading height={300} /> : all.length === 0 ? <Empty>در این وضعیت مشتری‌ای نیست.</Empty> : rows.length === 0 ? <Empty>«{query}» در این فهرست پیدا نشد.</Empty> : (
                <div className="table-wrap">
                  <table className="data sticky-name">
                    <thead>
                      <tr>
                        <th scope="col">مشتری</th>
                        <th scope="col" className="num">روز از آخرین خرید</th>
                        <th scope="col" className="num">فاصله معمول (روز)</th>
                        <th scope="col" className="num">خرید یک سال تا آخرین خرید</th>
                        <th scope="col">واسط فروش</th>
                        <th scope="col">شهر</th>
                        <th scope="col">آخرین خرید</th>
                      </tr>
                    </thead>
                    <tbody>
                      {rows.slice(0, limit).map((r) => (
                        <tr key={r.code}>
                          <th scope="row"><Link to={{ pathname: `/customers/${encodeURIComponent(r.code)}`, search: search.toString() }}>{r.name}</Link></th>
                          <td className="num main-value">{faNumber(r.days_since)}</td>
                          <td className="num">{faNumber(r.interval_days)}</td>
                          <td className="num">{columnValue(r.year_amount, "rial", scale, largest)}</td>
                          <td>{r.agent ?? "نامشخص"}</td>
                          <td>{r.city || "نامشخص"}</td>
                          <td>{faDate(r.last)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
              {rows.length > limit && (
                <button type="button" className="btn wide" onClick={() => setLimit(limit + PAGE)}>
                  نمایش {faNumber(Math.min(PAGE, rows.length - limit))} مشتری دیگر (از {faNumber(rows.length)})
                </button>
              )}
            </Card>
            {!filters.agent && shownAgents.length > 1 && (
              <Card title="هر واسط چند مشتری دیرکرده دارد؟" unit={`مبالغ به ${scale.label}؛ مشتری با آخرین واسطش شمرده می‌شود`}>
                <div className="table-wrap">
                  <table className="data sticky-name">
                    <thead><tr><th scope="col">واسط فروش</th><th scope="col" className="num">دیرکرده</th><th scope="col" className="num">خرید سالانه دیرکرده‌ها</th><th scope="col" className="num">تازه از دست رفته</th><th scope="col" className="num">همه مشتریان</th></tr></thead>
                    <tbody>
                      {shownAgents.map((a) => (
                        <tr key={a.label}>
                          <th scope="row">{a.agent ? <button type="button" onClick={() => { update({ agent: a.agent, status: null }); window.scrollTo(0, 0); }}>{a.label} <Icon name="chevron" size={14} /></button> : a.label}</th>
                          <td className="num main-value">{faNumber(a.overdue)}</td>
                          <td className="num">{columnValue(a.amount, "rial", scale, shownAgents[0].amount)}</td>
                          <td className="num">{faNumber(a.lost)}</td>
                          <td className="num">{faNumber(a.customers)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </Card>
            )}
          </>
        )}
      </div>
    </>
  );
}
