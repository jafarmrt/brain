import type { DebtRow, ReceivablesResponse } from "../api";
import { Card, Empty, ErrorBox, Loading, PageHead } from "../components/bits";
import { PillSelect } from "../components/FilterBar";
import { Icon } from "../components/Icon";
import { LongList } from "../components/LongList";
import { NoSnapshot } from "../components/NoSnapshot";
import { PageLink } from "../components/PageLink";
import { columnValue, faDate, faNumber, money, percent, pickMoneyScale, pickRowScale } from "../format";
import { useApi, useFilters, useUrlOption } from "../hooks";

function ageText(r: DebtRow): string {
  if (r.unexplained) return "نامشخص";
  return r.oldest_days === null ? "—" : `${faNumber(r.oldest_days)} روز`;
}

export function Receivables() {
  const { filters, update } = useFilters();
  const [side, setSide] = useUrlOption("side", "debit");
  const receivables = useApi<ReceivablesResponse>("receivables/", { agent: filters.agent, side });
  const data = receivables.data;
  if (data && !data.as_of) return <><PageHead title="مطالبات" /><NoSnapshot what="مانده مطالبات" admin="receivable" /></>;

  const debit = side === "debit";
  const scale = pickMoneyScale([data?.owed, data?.credit].map((v) => (v ?? 0) / 100));
  const rowScale = pickRowScale([data?.owed]);
  const rows = data?.rows ?? [];
  const largest = rows[0]?.balance ?? 0;
  const half = rows.findIndex((r) => r.running_pct >= 50) + 1;
  const first = debit ? rows.filter((r) => r.old_amount > 0).sort((a, b) => b.old_amount - a.old_amount).slice(0, 4) : [];
  const largestAge = Math.max(0, ...(data?.ages.map((a) => a.amount) ?? []));

  return (
    <>
      <PageHead title="مطالبات">{data && <>مانده حساب مشتریان در {faDate(data.as_of!)}</>}</PageHead>
      <form className="filterbar" onSubmit={(e) => e.preventDefault()} aria-label="فیلترها">
        <PillSelect label="واسط فروش" value={filters.agent ?? ""} active={!!filters.agent} onChange={(v) => update({ agent: v })}>
          <option value="">همه</option>
          {filters.agent && !data?.agent_options.includes(filters.agent) && <option value={filters.agent}>{filters.agent}</option>}
          {data?.agent_options.map((a) => <option key={a} value={a}>{a}</option>)}
        </PillSelect>
      </form>
      {receivables.error && <ErrorBox message={receivables.error} />}
      <div className="stack">
        {!data && receivables.loading && <Loading height={420} />}
        {data && (
          <>
            <div className="verdict-line">
              <h2>{data.owed ? `${money(data.owed, scale)} ${scale.label} از مشتریان طلب داریم` : "هیچ مشتری‌ای بدهکار نیست"}</h2>
              {data.owed > 0 && (
                <p className="muted">
                  {debit && half > 0 && half < data.debtors && `نیمی از آن نزد ${faNumber(half)} مشتری است. `}
                  {data.old_amount > 0 && `حدود ${percent(data.old_pct, 0)} طلب بیش از ${faNumber(data.old_days)} روز مانده یا عمرش معلوم نیست.`}
                </p>
              )}
            </div>
            {data.limited && <Empty>فقط مشتریانی این‌جا هستند که همه خریدهایشان در بخش شماست.</Empty>}
            <div className="grid kpis">
              <button type="button" className="card kpi pick" aria-pressed={debit} onClick={() => setSide("debit")}>
                <span className="label">طلب از مشتریان</span>
                <span className="value">{money(data.owed, scale)}<span className="u">{scale.label}</span></span>
                <span className="prev">{faNumber(data.debtors)} مشتری بدهکار</span>
              </button>
              <button type="button" className="card kpi pick" aria-pressed={!debit} onClick={() => setSide("credit")}>
                <span className="label">پیش‌دریافت و بستانکاری</span>
                <span className="value">{money(data.credit, scale)}<span className="u">{scale.label}</span></span>
                <span className="prev">{faNumber(data.creditors)} مشتری بستانکار</span>
              </button>
              <div className="card kpi static">
                <span className="label">مانده خالص</span>
                <span className="value">{money(data.net, scale)}<span className="u">{scale.label}</span></span>
                <span className="prev">طلب منهای بستانکاری</span>
              </div>
              {data.collection_days !== null && (
                <div className="card kpi static">
                  <span className="label">دوره وصول</span>
                  <span className="value">{faNumber(data.collection_days)}<span className="u">روز فروش</span></span>
                  <span className="prev">طلب ÷ میانگین فروش روزانه یک سال</span>
                </div>
              )}
            </div>
            {debit && data.owed > 0 && (
              <div className="grid halves">
                <Card title="این طلب چند روز مانده است؟" unit={`تخمینی، ${scale.label}`}>
                  <div className="age-rows">
                    {data.ages.map((a) => (
                      <div key={a.name}>
                        <span>{a.label}</span>
                        <span className="bar"><i style={{ width: largestAge ? `${(a.amount / largestAge) * 100}%` : 0 }} /></span>
                        <b>{money(a.amount, scale)}</b>
                        <small>{faNumber(a.count)} مشتری</small>
                      </div>
                    ))}
                  </div>
                  <p className="muted small">سررسید در داده نیست. فرض شده هر پرداخت، قدیمی‌ترین فاکتور را تسویه کرده است؛ پس طلب باقی‌مانده مال آخرین فاکتورهاست. «نامشخص» یعنی طلب از جمع فاکتورهای موجود همان مشتری بیشتر است: یا پیش از این داده‌هاست یا از فروش نیست.</p>
                </Card>
                <Card title="اول این‌ها را پیگیری کنید" unit={`بیشترین طلب قدیمی‌تر از ${faNumber(data.old_days)} روز یا با عمر نامشخص`} className="attention">
                  {first.length === 0 ? <Empty>طلب قدیمی نداریم.</Empty> : (
                    <ul>
                      {first.map((r) => (
                        <li key={r.code}>
                          <span>
                            <span className="attention-name"><strong>{r.name}</strong></span>
                            <span className="attention-text"><small>
                              {r.days_since === null ? "در این داده‌ها خریدی ندارد" : `آخرین خرید ${faNumber(r.days_since)} روز پیش`}؛ واسط: {r.agent ?? "نامشخص"}
                            </small></span>
                            <span className="attention-pace"><b>{money(r.old_amount, scale)}</b><small>{scale.label}</small></span>
                          </span>
                        </li>
                      ))}
                    </ul>
                  )}
                </Card>
              </div>
            )}
            <LongList<DebtRow> title={debit ? "مشتریان بدهکار" : "مشتریان بستانکار"} loading={receivables.loading} rows={rows} noun="مشتری"
              unit={`${faNumber(data.count)} مشتری؛ مبالغ به ${rowScale.label}، از بزرگ‌ترین مانده`}
              intro={debit ? undefined : "پول این مشتری‌ها نزد شرکت است: پیش‌دریافت، برگشتی یا پرداخت اضافه."}
              empty="مشتری‌ای در این فهرست نیست." searchLabel="نام مشتری یا واسط" search={(r) => `${r.name} ${r.agent ?? ""} ${r.code}`}
              columns={[
                { label: "مشتری", cell: (r) => r.known ? <PageLink page="customers" to={`/customers/${encodeURIComponent(r.code)}?kind=all`}>{r.name}</PageLink> : r.name },
                { label: debit ? "طلب" : "بستانکاری", num: true, main: true, cell: (r) => columnValue(r.balance, "rial", rowScale, largest) },
                { label: "سهم", num: true, cell: (r) => percent(r.share_pct) },
                ...(debit ? [{ label: "قدیمی‌ترین بخش (تخمینی)", num: true, cell: ageText }] : []),
                { label: "خرید یک سال اخیر", num: true, cell: (r) => columnValue(r.year_amount, "rial", rowScale, largest) },
                { label: "آخرین خرید", cell: (r) => (r.last ? faDate(r.last) : "—") },
                { label: "واسط فروش", cell: (r) => r.agent ?? "نامشخص" },
              ]}
              csv={{
                name: `receivables-${side}`,
                header: ["کد تفصیلی", "مشتری", debit ? "طلب (ریال)" : "بستانکاری (ریال)", "طلب قدیمی یا نامشخص (ریال)", "عمر تخمینی قدیمی‌ترین بخش (روز)", "خرید یک سال اخیر با مالیات (ریال)", "آخرین خرید", "واسط فروش"],
                cells: (r) => [r.code, r.name, r.balance, r.old_amount, r.unexplained ? "نامشخص" : r.oldest_days, r.year_amount, r.last, r.agent],
              }} />
            {!filters.agent && data.agents.length > 1 && (
              <Card title="طلب هر واسط فروش" unit={`مبالغ به ${rowScale.label}`}>
                <div className="table-wrap">
                  <table className="data sticky-name">
                    <thead><tr><th scope="col">واسط فروش</th><th scope="col" className="num">طلب</th><th scope="col" className="num">قدیمی یا نامشخص</th><th scope="col" className="num">مشتری بدهکار</th><th scope="col" className="num">بستانکاری مشتریان</th></tr></thead>
                    <tbody>
                      {data.agents.map((a) => (
                        <tr key={a.label}>
                          <th scope="row">{a.agent ? <button type="button" onClick={() => { update({ agent: a.agent }); window.scrollTo(0, 0); }}>{a.label} <Icon name="chevron" size={14} /></button> : a.label}</th>
                          <td className="num main-value">{columnValue(a.owed, "rial", rowScale, data.agents[0].owed)}</td>
                          <td className="num">{columnValue(a.old, "rial", rowScale, data.agents[0].owed)}</td>
                          <td className="num">{faNumber(a.count)}</td>
                          <td className="num">{columnValue(a.credit, "rial", rowScale, data.agents[0].owed)}</td>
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
