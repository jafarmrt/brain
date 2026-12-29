import { useEffect, useState, type ReactNode } from "react";

import { query, type LinesResponse } from "../api";
import { Card, Empty, ErrorBox, Loading, PageHead } from "../components/bits";
import { FilterBar } from "../components/FilterBar";
import { Icon } from "../components/Icon";
import { faDigits, faNumber, faRange } from "../format";
import { useApi, useFilters } from "../hooks";

/** The invoice lines behind every number, in full rials so they can be checked against the paper invoice. */
export function InvoiceLines({ switcher }: { switcher: ReactNode }) {
  const { filters, update, search } = useFilters();
  const page = Math.max(1, Number(search.get("page")) || 1);
  const invoice = search.get("invoice") ?? "";
  const [typed, setTyped] = useState(invoice);
  useEffect(() => setTyped(invoice), [invoice]);
  const params = { ...filters, invoice };
  const lines = useApi<LinesResponse>("lines/", { ...params, page });
  const data = lines.data;
  const pages = data ? Math.max(1, Math.ceil(data.count / data.page_size)) : 1;
  const numeric = (kind: string) => kind === "rial" || kind === "number";
  return (
    <>
      <PageHead title="تحلیل جزئیات">{data && faRange(data.period.from, data.period.to)}</PageHead>
      <FilterBar />
      <div className="view-row">{switcher}</div>
      <Card title="ریز فاکتورها"
        unit={data ? `${faNumber(data.count)} قلم، جمعاً ${faNumber(data.total ?? 0)} ریال خالص بدون مالیات` : undefined}
        actions={data && data.count > 0 && <a className="btn" href={`/api/lines.csv${query(params)}`}><Icon name="download" size={18} /> خروجی اکسل همه قلم‌ها</a>}>
        <form className="list-tools" onSubmit={(e) => { e.preventDefault(); update({ invoice: typed.trim(), page: null }); }}>
          <label className="search">
            <Icon name="search" size={18} />
            <span className="visually-hidden">شماره فاکتور</span>
            <input type="search" value={typed} placeholder="شماره کامل فاکتور" onChange={(e) => { setTyped(e.target.value); if (!e.target.value) update({ invoice: null, page: null }); }} />
          </label>
        </form>
        {lines.error && <ErrorBox message={lines.error} />}
        {lines.loading ? <Loading height={400} /> : data && (data.rows.length === 0 ? <Empty>{invoice ? "فاکتوری با این شماره در این دوره و فیلترها نیست." : "برای این فیلترها فاکتوری ثبت نشده است."}</Empty> : (
          <div className="table-wrap">
            <table className="data">
              <thead><tr>{data.columns.map((c) => <th key={c.name} scope="col" className={numeric(c.kind) ? "num" : undefined}>{c.label}</th>)}</tr></thead>
              <tbody>
                {data.rows.map((row, i) => (
                  <tr key={(page - 1) * data.page_size + i}>
                    {row.map((v, j) => {
                      const { kind, name } = data.columns[j];
                      if (numeric(kind)) return <td key={j} className="num">{faNumber(v as number | null, kind === "number" ? 2 : 0)}</td>;
                      return <td key={j}>{v === null || v === "" ? "—" : kind === "date" || name === "invoice_no" ? <bdi>{kind === "date" ? faDigits(v) : v}</bdi> : v}</td>;
                    })}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ))}
        {pages > 1 && (
          <nav className="pager" aria-label="صفحه‌های فهرست">
            <button type="button" className="btn" disabled={page <= 1} onClick={() => update({ page: page - 1 === 1 ? null : page - 1 })}>قبلی</button>
            <span>صفحه {faNumber(page)} از {faNumber(pages)}</span>
            <button type="button" className="btn" disabled={page >= pages} onClick={() => update({ page: page + 1 })}>بعدی</button>
          </nav>
        )}
      </Card>
    </>
  );
}
