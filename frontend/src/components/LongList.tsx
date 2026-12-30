import { useEffect, useState, type ReactNode } from "react";

import { faNumber } from "../format";
import { downloadCsv, searchable, type Cell } from "../lists";
import { Card, Empty, Loading } from "./bits";
import { Icon } from "./Icon";

const PAGE = 20;

export interface Column<T> {
  label: string;
  /** Right-aligned digits. */
  num?: boolean;
  main?: boolean;
  cell: (row: T) => ReactNode;
}

/** A long table on a card: search, twenty rows at a time, and an export of everything that matches. */
export function LongList<T extends { code: string }>({ title, unit, intro, rows, noun, columns, search, searchLabel, loading, empty, csv }: {
  title: ReactNode; unit?: ReactNode; intro?: ReactNode; rows: T[];
  /** What one row is, for «show 20 more …». */
  noun: string;
  columns: Column<T>[]; search: (row: T) => string; searchLabel: string; loading?: boolean; empty: string;
  csv: { name: string; header: string[]; cells: (row: T) => Cell[] };
}) {
  const [query, setQuery] = useState("");
  const [limit, setLimit] = useState(PAGE);
  // Another list was opened: start it from the top, without the old search.
  useEffect(() => {
    setQuery("");
    setLimit(PAGE);
  }, [csv.name]);
  const wanted = searchable(query.trim());
  const found = wanted ? rows.filter((r) => searchable(search(r)).includes(wanted)) : rows;
  return (
    <Card title={title} unit={unit}
      actions={<button type="button" className="btn" disabled={!found.length || loading} onClick={() => downloadCsv(found, csv.header, csv.cells, `${csv.name}.csv`)}>
        <Icon name="download" size={18} /> خروجی اکسل</button>}>
      {(intro || rows.length > 10) && (
        <div className="list-tools">
          <p className="muted small rule">{intro}</p>
          {rows.length > 10 && (
            <label className="search">
              <Icon name="search" size={18} />
              <span className="visually-hidden">جستجو</span>
              <input type="search" value={query} placeholder={searchLabel} onChange={(e) => { setQuery(e.target.value); setLimit(PAGE); }} />
            </label>
          )}
        </div>
      )}
      {loading ? <Loading height={300} /> : rows.length === 0 ? <Empty>{empty}</Empty> : found.length === 0 ? <Empty>«{query}» در این فهرست پیدا نشد.</Empty> : (
        <div className="table-wrap">
          <table className="data sticky-name long">
            <thead><tr>{columns.map((c) => <th key={c.label} scope="col" className={c.num ? "num" : undefined}>{c.label}</th>)}</tr></thead>
            <tbody>
              {found.slice(0, limit).map((r) => (
                <tr key={r.code}>
                  {columns.map((c, i) => i === 0 ? <th key={c.label} scope="row">{c.cell(r)}</th>
                    : <td key={c.label} className={c.num ? `num${c.main ? " main-value" : ""}` : undefined}>{c.cell(r)}</td>)}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {!loading && found.length > limit && (
        <button type="button" className="btn wide" onClick={() => setLimit(limit + PAGE)}>
          نمایش {faNumber(Math.min(PAGE, found.length - limit))} {noun} دیگر (از {faNumber(found.length)})
        </button>
      )}
    </Card>
  );
}
