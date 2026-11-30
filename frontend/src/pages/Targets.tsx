import { useNavigate } from "react-router-dom";

import type { AttainmentResponse, TargetBlock, TargetResult } from "../api";
import { Bullet } from "../components/Bullet";
import { Card, Delta, Empty, ErrorBox, Loading, Segmented, Status, Tabs } from "../components/bits";
import { useApp } from "../context";
import { faDigits, faNumber, money, MONTHS, percent, pickMoneyScale, UNIT_LABEL, type MoneyScale } from "../format";
import { useApi, useFilters, useUrlOption } from "../hooks";

type Measure = "amount" | "quantity";
type Dim = "target_unit" | "product_group" | "agent" | "org";

const DIM_TABS: { value: Dim; label: string }[] = [
  { value: "target_unit", label: "واحدهای فروش" },
  { value: "product_group", label: "گروه‌های کالا" },
  { value: "agent", label: "واسط‌های فروش" },
  { value: "org", label: "شعبه‌ها" },
];

const BASIS: Record<TargetResult["pace_basis"], string> = {
  monthly_targets: "بر اساس اهداف ماهانه",
  seasonal: "بر اساس الگوی فصلی سال‌های گذشته",
  days: "بر اساس روزهای سپری‌شده",
};

function blockOf(result: TargetResult, measure: Measure): TargetBlock | null {
  return measure === "amount" ? result.amount : result.quantity;
}

function amountText(value: number | null | undefined, measure: Measure, scale: MoneyScale, unit: string) {
  if (measure === "amount") return `${money(value, scale)} ${scale.label}`;
  return `${faNumber(value)} ${UNIT_LABEL[unit] ?? ""}`;
}

function Hero({ result, measure, scale }: { result: TargetResult; measure: Measure; scale: MoneyScale }) {
  const block = blockOf(result, measure);
  if (!block) return <Empty>برای کل شرکت هدف {measure === "amount" ? "مبلغی" : "مقداری"} ثبت نشده است.</Empty>;
  const unit = result.quantity_unit;
  return (
    <Card>
      <div className="hero">
        <div>
          <div className="muted small">تحقق هدف کل شرکت</div>
          <div className="hero-number">{percent(block.attainment_pct, 0)}</div>
          <Status status={block.status} />
          <div className="muted small" style={{ marginTop: 6 }}>
            انتظار تا امروز: {percent(result.expected_share_pct, 0)} هدف ({BASIS[result.pace_basis]})
          </div>
        </div>
        <div className="stack">
          <Bullet block={block} label={`فروش ${percent(block.attainment_pct, 0)} هدف؛ انتظار تا امروز ${percent(result.expected_share_pct, 0)}`} />
          <div className="facts">
            <div className="fact"><span>فروش تا امروز</span><b>{amountText(block.actual, measure, scale, unit)}</b></div>
            <div className="fact"><span>هدف</span><b>{amountText(block.target, measure, scale, unit)}</b></div>
            <div className="fact"><span>سرعت (عملکرد ÷ انتظار تا امروز)</span><b>{percent(block.pace_pct, 0)}</b></div>
            <div className="fact"><span>پیش‌بینی پایان دوره با همین سرعت</span><b>{amountText(block.forecast, measure, scale, unit)}</b></div>
            <div className="fact"><span>فروش لازم در هر ماه باقی‌مانده</span><b>{amountText(block.required_per_month, measure, scale, unit)}</b></div>
            {measure === "amount" && (
              <div className="fact"><span>نسبت به دوره مشابه پارسال</span><b><Delta change={result.amount_vs_last_year_pct} /></b></div>
            )}
          </div>
        </div>
      </div>
    </Card>
  );
}

function Row({ result, measure, scale, onOpen }: { result: TargetResult; measure: Measure; scale: MoneyScale; onOpen: () => void }) {
  const block = blockOf(result, measure)!;
  return (
    <div className="bullet-row" role="button" tabIndex={0} onClick={onOpen} onKeyDown={(e) => e.key === "Enter" && onOpen()}
      style={{ cursor: "pointer" }} title="جزئیات این بخش">
      <div className="bullet-name">
        <strong>{result.label}</strong>
        <Status status={block.status} />
      </div>
      <Bullet block={block} label={`${result.label}: تحقق ${percent(block.attainment_pct, 0)}، انتظار تا امروز ${percent(result.expected_share_pct, 0)}`} />
      <div className="bullet-stats">
        <div><span>تحقق</span><b>{percent(block.attainment_pct, 0)}</b></div>
        <div><span>سرعت</span><b>{percent(block.pace_pct, 0)}</b></div>
        <div><span>پیش‌بینی</span><b>{percent(block.forecast_pct, 0)}</b></div>
        <div style={{ gridColumn: "1 / -1" }}>
          <span>فروش {amountText(block.actual, measure, scale, result.quantity_unit)} از {amountText(block.target, measure, scale, result.quantity_unit)}؛ لازم در هر ماه: {amountText(block.required_per_month, measure, scale, result.quantity_unit)}</span>
        </div>
      </div>
    </div>
  );
}

export function Targets() {
  const navigate = useNavigate();
  const { filters, update } = useFilters();
  const [measure, setMeasure] = useUrlOption("measure", "amount") as [Measure, (v: string) => void];
  const [dim, setDim] = useUrlOption("dims", "target_unit") as [Dim, (v: string) => void];
  const base = { year: filters.year, month: filters.month };
  const company = useApi<AttainmentResponse>("targets/attainment/", { ...base, dims: "company" });
  const list = useApi<AttainmentResponse>("targets/attainment/", { ...base, dims: dim });

  const companyResult = company.data?.results[0];
  const rows = (list.data?.results ?? []).filter((r) => blockOf(r, measure));
  const scale = pickMoneyScale([companyResult?.amount?.target, ...rows.map((r) => r.amount?.target)]);
  const asOf = company.data?.as_of;
  const period = filters.month ? `${MONTHS[Number(filters.month) - 1]} ${faDigits(company.data?.year ?? "")}` : `سال ${faDigits(company.data?.year ?? "")}`;

  return (
    <>
      <div className="page-head">
        <h1>هدف و عملکرد</h1>
        {asOf && (
          <span className="sub">
            {period} · داده تا {faDigits(asOf)}
            {companyResult && ` · ${faNumber(companyResult.days_left)} روز مانده`}
          </span>
        )}
      </div>
      <form className="filterbar" onSubmit={(e) => e.preventDefault()}>
        <PeriodSelect year={filters.year} month={filters.month} onChange={update} />
        <div className="field">
          <span>سنجه</span>
          <Segmented label="مبلغ یا مقدار" value={measure} onChange={setMeasure}
            options={[{ value: "amount", label: "مبلغ" }, { value: "quantity", label: "مقدار" }]} />
        </div>
      </form>

      {company.error && <ErrorBox message={company.error} />}
      {company.loading ? <Loading height={180} /> : companyResult ? <Hero result={companyResult} measure={measure} scale={scale} />
        : <Empty>برای این دوره هدف کل شرکت ثبت نشده است. اهداف را در پنل مدیریت ← اهداف فروش وارد کنید.</Empty>}

      <div style={{ height: 14 }} />
      <Card
        title="به تفکیک"
        actions={
          <div className="legend" aria-label="راهنما">
            <span><i className="sw-fill" />فروش تا امروز</span>
            <span><i className="sw-track" />هدف کامل</span>
            <span><i className="sw-exp" />جایی که باید تا امروز می‌بودیم</span>
          </div>
        }
      >
        <Tabs value={dim} onChange={setDim} options={DIM_TABS} />
        {list.error && <ErrorBox message={list.error} />}
        {list.loading ? <Loading /> : rows.length === 0 ? (
          <Empty>برای این بخش هدف {measure === "amount" ? "مبلغی" : "مقداری"} ثبت نشده است.</Empty>
        ) : (
          <div className="bullet-list">
            {rows.map((r) => (
              <Row key={r.id} result={r} measure={measure} scale={scale}
                onOpen={() => navigate({ pathname: "/explore", search: new URLSearchParams({
                  ...Object.fromEntries(Object.entries(filters)), ...Object.fromEntries(Object.entries(r.filter).map(([k, v]) => [k, String(v)])),
                  by: dim === "product_group" ? "level2" : "product_group",
                }).toString() })}
              />
            ))}
          </div>
        )}
        <p className="muted small">ترتیب: عقب‌مانده‌ترین‌ها اول. «سرعت» یعنی فروش تا امروز نسبت به جایی که طبق برنامه باید می‌بودیم؛ «پیش‌بینی» یعنی اگر با همین سرعت ادامه دهیم، چند درصد هدف محقق می‌شود.</p>
      </Card>
    </>
  );
}

function PeriodSelect({ year, month, onChange }: { year?: string; month?: string; onChange: (c: Record<string, string | null>) => void }) {
  const { options } = useApp();
  const latest = options?.years.at(-1);
  return (
    <>
      <label className="field">
        <span>سال</span>
        <select value={year ?? String(latest ?? "")} onChange={(e) => onChange({ year: e.target.value === String(latest) ? null : e.target.value })}>
          {[...(options?.years ?? [])].reverse().map((y) => <option key={y} value={y}>{faDigits(y)}</option>)}
        </select>
      </label>
      <label className="field">
        <span>دوره هدف</span>
        <select value={month ?? ""} onChange={(e) => onChange({ month: e.target.value || null })}>
          <option value="">سالانه</option>
          {MONTHS.map((m, i) => <option key={m} value={i + 1}>{m}</option>)}
        </select>
      </label>
    </>
  );
}

