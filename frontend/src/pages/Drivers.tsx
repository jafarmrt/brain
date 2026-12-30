import { useState } from "react";

import type { ChangeSplit, DriversResponse, Effect, MoverSide, MoversResponse, Term } from "../api";
import { Card, Delta, Empty, ErrorBox, Loading, MetricInfo, PageHead, Segmented } from "../components/bits";
import { FilterBar, PillSelect } from "../components/FilterBar";
import { Icon } from "../components/Icon";
import { PageLink } from "../components/PageLink";
import { dimensionLabel, nextDimension, rememberLabel } from "../dimensions";
import { faNumber, faRange, money, percent, pickRowScale, signedMoney, type MoneyScale } from "../format";
import { useApi, useFilters, useUrlOption } from "../hooks";
import { explainChange } from "../reasons";

const TABLE_BY = ["product_group", "level1", "level2", "level3", "level4", "product"];
const WHO = ["customer", "agent", "product", "channel", "city"];
const ROWS = 30;
const LOW_COVERAGE = 50; // percent; below this the price effect speaks for less than half of sales

/** From last year's sales to this year's, one step per cause. Each bar starts where the one above it ended. */
function Bridge({ total, terms, scale }: { total: ChangeSplit; terms: Term[]; scale: MoneyScale }) {
  const [open, setOpen] = useState<Term | null>(null);
  let level = total.previous;
  const steps = terms.filter((t) => t.name === "price" || t.name === "quantity" || Math.abs(total.effects[t.name as Effect]) >= 1).map((term) => {
    const from = level;
    level += total.effects[term.name as Effect];
    return { term, from, to: level };
  });
  const ends = [0, total.previous, total.value, ...steps.map((s) => s.to)];
  const low = Math.min(...ends);
  const width = Math.max(...ends) - low || 1;
  const at = (from: number, to: number) => ({
    insetInlineStart: `${((Math.min(from, to) - low) / width) * 100}%`, width: `${(Math.abs(to - from) / width) * 100}%`,
  });
  const whole = (label: string, value: number, className: string) => (
    <div className="bridge-row whole">
      <span className="name">{label}</span>
      <span className="val"><b>{money(value, scale)}</b></span>
      <span className="track"><i className={className} style={at(0, value)} /></span>
    </div>
  );
  return (
    <div className="bridge">
      {whole("فروش پارسال", total.previous, "before")}
      {steps.map(({ term, from, to }) => (
        <div key={term.name} className="bridge-row">
          <button type="button" className="name" onClick={() => setOpen(term)} aria-haspopup="dialog">{term.label} <Icon name="info" size={15} /></button>
          <span className={`val ${to >= from ? "good" : "bad"}`}><b>{signedMoney(to - from, scale)}</b></span>
          <span className="track"><i className={to >= from ? "up" : "down"} style={at(from, to)} /></span>
        </div>
      ))}
      {whole("فروش امسال", total.value, "now")}
      {open && <MetricInfo metric={open} onClose={() => setOpen(null)} />}
    </div>
  );
}

function Movers({ who, scale }: { who: string; scale: MoneyScale }) {
  const { filters } = useFilters();
  const movers = useApi<MoversResponse>("movers/", { ...filters, by: who, limit: 8 });
  const { up, down } = movers.data ?? {};
  const largest = Math.max(1, ...[...(up?.rows ?? []), ...(down?.rows ?? [])].map((r) => Math.abs(r.change)));
  const target = (filter: Record<string, string | number>) =>
    who === "customer" ? `/customers/${encodeURIComponent(String(filter.customer))}`
      : { pathname: "/explore", search: new URLSearchParams({ ...filters, ...Object.fromEntries(Object.entries(filter).map(([k, v]) => [k, String(v)])), by: nextDimension(who, filters) ?? "customer" }).toString() };
  const side = (title: string, data: MoverSide | undefined, tone: "up" | "down") => (
    <div>
      <h3>{title} {data && data.count > 0 && <small>{faNumber(data.count)} {dimensionLabel(who)}، جمعاً {signedMoney(data.total, scale)}</small>}</h3>
      {data?.rows.length === 0 && <p className="muted">موردی نیست.</p>}
      <ul className="movers">
        {data?.rows.map((r, i) => {
          const body = (
            <>
              <span className="name">{r.label}</span>
              <span className={`val ${tone === "up" ? "good" : "bad"}`}><b>{signedMoney(r.change, scale)}</b></span>
              <small className="was">{r.previous === 0 ? "پارسال خریدی نبود" : r.value === 0 ? `از ${money(r.previous, scale)} به صفر` : `از ${money(r.previous, scale)} به ${money(r.value, scale)}`}</small>
              <span className="bar"><i className={tone} style={{ width: `${(Math.abs(r.change) / largest) * 100}%` }} /></span>
            </>
          );
          return (
            <li key={r.label + i}>
              {r.filter ? <PageLink page={who === "customer" ? "customers" : "explore"} to={target(r.filter)} onClick={() => Object.entries(r.filter!).forEach(([k, v]) => rememberLabel(k, v, r.label))}>{body}</PageLink> : <span>{body}</span>}
            </li>
          );
        })}
      </ul>
    </div>
  );
  if (movers.error) return <ErrorBox message={movers.error} />;
  if (movers.loading) return <Loading height={320} />;
  return (
    <>
      <p className="muted small">به {scale.label}، از بیشترین تغییر ریالی</p>
      <div className="grid two">
        {side("بیشترین کاهش", down, "down")}
        {side("بیشترین افزایش", up, "up")}
      </div>
    </>
  );
}

export function Drivers() {
  const { filters, update } = useFilters();
  const [by, setBy] = useUrlOption("by", "product_group");
  const [compare, setCompare] = useUrlOption("compare", "product");
  const [who, setWho] = useUrlOption("who", "customer");
  const drivers = useApi<DriversResponse>("drivers/", { ...filters, by, compare, limit: ROWS });
  const data = drivers.data;
  const total = data?.total;
  const scale = pickRowScale([total?.value, total?.previous]);
  const verdict = total && explainChange(total);
  const next = nextDimension(by, filters);
  const drillTo = next && TABLE_BY.includes(next) ? next : undefined;
  const nothing = total && total.value === 0 && total.previous === 0;
  const lowCoverage = total && total.comparable_pct !== null && total.comparable_pct < LOW_COVERAGE;

  return (
    <>
      <PageHead title="علت تغییر فروش">
        {data && <>{faRange(data.period.from, data.period.to)}، در مقایسه با {faRange(data.previous_period.from, data.previous_period.to)}</>}
      </PageHead>
      <FilterBar />
      {drivers.error && <ErrorBox message={drivers.error} />}
      <div className="stack">
        {drivers.loading ? <Loading height={380} /> : nothing ? <Empty>برای این فیلترها فروشی ثبت نشده است.</Empty> : data && total && verdict && (
          <>
            <Card className="headline">
              <div>
                <h2>{verdict.title}</h2>
                {verdict.detail && <p className="muted">{verdict.detail}</p>}
              </div>
              <div className="facts">
                <div className="fact"><span>تغییر فروش</span><b>{signedMoney(total.change, scale)} {scale.label}</b><Delta change={total.change_pct} words /></div>
                <div className="fact"><span>قیمت همان کالاها</span><b><Delta change={total.price_change_pct} neutral /></b><small>پس از تخفیف، بدون مالیات</small></div>
                <div className="fact"><span>مقدار همان کالاها</span><b><Delta change={total.quantity_change_pct} /></b><small>با قیمت‌های پارسال</small></div>
                <div className="fact"><span>سهم کالاهای قابل مقایسه</span><b>{percent(total.comparable_pct, 0)}</b><small>از فروش این دوره</small></div>
              </div>
            </Card>
            <Card title="از فروش پارسال تا فروش امسال" unit={`خالص بدون مالیات، ${scale.label}`}
              actions={
                <Segmented label="مبنای مقایسه" value={data.by === "product" ? "product" : compare} onChange={setCompare}
                  options={[{ value: "product", label: "کد کالا" }, { value: "level4", label: "سطح چهار" }]} />
              }>
              {lowCoverage && compare === "product" && data.by !== "product" && (
                <div className="notice warning inline"><Icon name="alert" /><span>
                  بیشتر فروش از کدهایی است که پارسال نبودند، پس اثر قیمت فقط بخش کوچکی را نشان می‌دهد. مبنای «سطح چهار» همه کدهای یک سطح چهار را با هم مقایسه می‌کند.
                </span></div>
              )}
              <Bridge total={total} terms={data.definitions} scale={scale} />
            </Card>
            <Card title="کدام کالاها؟" unit={`${scale.label}؛ مرتب بر اساس بزرگ‌ترین تغییر`}
              actions={
                <PillSelect label="به تفکیک" value={by} onChange={setBy}>
                  {TABLE_BY.map((d) => <option key={d} value={d}>{dimensionLabel(d)}</option>)}
                </PillSelect>
              }>
              <div className="table-wrap">
                <table className="data sticky-name">
                  <thead>
                    <tr>
                      <th scope="col">{dimensionLabel(by)}</th>
                      <th scope="col" className="num">فروش</th>
                      <th scope="col" className="num">تغییر فروش</th>
                      <th scope="col" className="num">از قیمت</th>
                      <th scope="col" className="num">از مقدار و ترکیب</th>
                      <th scope="col" className="num">از کالاهای آمده، رفته و برگشتی</th>
                      <th scope="col" className="num">تغییر قیمت</th>
                      <th scope="col" className="num">تغییر مقدار</th>
                    </tr>
                  </thead>
                  <tbody>
                    {data.rows.map((row, i) => {
                      const { effects } = row;
                      const drill = row.filter && drillTo ? () => {
                        for (const [k, v] of Object.entries(row.filter!)) rememberLabel(k, v, row.label);
                        update({ ...row.filter, by: drillTo });
                      } : undefined;
                      return (
                        <tr key={row.label + i}>
                          <th scope="row">{drill ? <button type="button" onClick={drill}>{row.label} <Icon name="chevron" size={14} /></button> : row.label}</th>
                          <td className="num">{money(row.value, scale)}</td>
                          <td className="num main-value">{signedMoney(row.change, scale)}</td>
                          <td className="num">{signedMoney(effects.price, scale)}</td>
                          <td className="num">{signedMoney(effects.quantity + effects.mix, scale)}</td>
                          <td className="num">{signedMoney(effects.new + effects.gone + effects.other, scale)}</td>
                          <td className="num"><Delta change={row.price_change_pct} neutral /></td>
                          <td className="num"><Delta change={row.quantity_change_pct} /></td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
              {data.count > data.rows.length && <p className="muted small">{faNumber(data.rows.length)} ردیف با بزرگ‌ترین تغییر از {faNumber(data.count)} ردیف.</p>}
            </Card>
            <Card title="چه کسی و کجا؟" actions={
              <div className="status-chips" role="group" aria-label="تفکیک بر اساس">
                {WHO.map((d) => <button key={d} type="button" aria-pressed={who === d} onClick={() => setWho(d)}>{dimensionLabel(d)}</button>)}
              </div>
            }>
              <Movers who={who} scale={scale} />
            </Card>
          </>
        )}
      </div>
    </>
  );
}
