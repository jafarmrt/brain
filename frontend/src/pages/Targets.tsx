import type { ReactNode } from "react";

import type { AttainmentResponse, TargetBlock, TargetResult } from "../api";
import { Bullet } from "../components/Bullet";
import { Card, Delta, Empty, ErrorBox, Loading, PageHead, Segmented, Status, STATUS_LABEL, Tabs } from "../components/bits";
import { PeriodPills } from "../components/FilterBar";
import { Icon } from "../components/Icon";
import { PageLink } from "../components/PageLink";
import { useApp } from "../context";
import { faDate, faDigits, faNumber, money, MONTHS, percent, pickMoneyScale, UNIT_LABEL, type MoneyScale } from "../format";
import { useApi, useFilters, useUrlOption } from "../hooks";
import { amountText, blockOf, derivedNote, detailSearch, NoTargets, outsideNote, useMeasure, type Measure, type TargetDim } from "../targets";
import { TargetGrid } from "./TargetGrid";
import { TargetMonths } from "./TargetMonths";
import { TargetReport } from "./TargetReport";

const DIM_TABS: { value: TargetDim; label: string }[] = [
  { value: "target_unit", label: "واحدهای فروش" },
  { value: "product_group", label: "گروه‌های کالا" },
  { value: "agent", label: "واسط‌های فروش" },
  { value: "org", label: "شعبه‌ها" },
];

const BASIS: Record<TargetResult["pace_basis"], string> = {
  monthly_targets: "بر اساس هدف‌های ماهانه",
  seasonal: "بر اساس الگوی فصلی سال‌های گذشته",
  days: "بر اساس روزهای سپری‌شده",
};

const STATUSES: TargetBlock["status"][] = ["behind", "close", "ahead", "no_data"];

function Hero({ result, measure, scale }: { result: TargetResult; measure: Measure; scale: MoneyScale }) {
  const block = blockOf(result, measure);
  if (!block) return <Empty><NoTargets what={`هدف ${measure === "amount" ? "مبلغی" : "مقداری"} کل شرکت`} /></Empty>;
  const text = (v: number | null) => amountText(v, measure, scale, result.quantity_unit);
  const note = derivedNote(result);
  const outside = measure === "amount" ? outsideNote(result) : null;
  const ended = result.days_left === 0;
  return (
    <Card className="hero">
      <div className="hero-lead">
        <span className="muted">تحقق هدف کل شرکت</span>
        <span className="hero-number">{percent(block.attainment_pct, 0)}</span>
        <Status status={block.status} />
        {note && <span className="muted small">{note}</span>}
      </div>
      <div className="stack">
        <Bullet block={block} expectedLabel={ended ? undefined : result.expected_share_pct}
          label={`فروش ${percent(block.attainment_pct, 0)} هدف؛ انتظار تا امروز ${percent(result.expected_share_pct, 0)}`} />
        <div className="facts">
          <div className="fact"><span>{ended ? "فروش دوره" : "فروش تا امروز"}</span><b>{text(block.actual)}</b>{measure === "amount" && <Delta change={result.amount_vs_last_year_pct} words />}</div>
          <div className="fact"><span>هدف</span><b>{text(block.target)}</b></div>
          {block.forecast !== null && !ended && <div className="fact"><span>با همین روند می‌رسیم به</span><b>{percent(block.forecast_pct, 0)} هدف</b><small>{text(block.forecast)}</small></div>}
          {block.required_per_month !== null && result.month === null && !ended && <div className="fact"><span>لازم در هر ماه باقی‌مانده</span><b>{text(block.required_per_month)}</b></div>}
        </div>
        {!ended && <p className="muted small">«باید تا امروز» {BASIS[result.pace_basis]} حساب شده است.</p>}
        {outside && <p className="muted small">{outside}</p>}
      </div>
    </Card>
  );
}

function Row({ result, dim, measure, scale, filters }: { result: TargetResult; dim: TargetDim; measure: Measure; scale: MoneyScale; filters: Record<string, string> }) {
  const block = blockOf(result, measure)!;
  const value = (v: number | null) => (measure === "amount" ? money(v, scale) : faNumber(v));
  const unit = measure === "amount" ? "" : ` ${UNIT_LABEL[result.quantity_unit] ?? ""}`;
  const note = derivedNote(result);
  return (
    <PageLink page="explore" className="target-row" to={{ pathname: "/explore", search: detailSearch(result, dim, filters) }}>
      <span className="target-name">
        <strong>{result.label}</strong>
        <Status status={block.status} />
        {note && <small>{note}</small>}
      </span>
      <span className="target-bar">
        <Bullet block={block} label={`تحقق ${percent(block.attainment_pct, 0)}، انتظار تا امروز ${percent(result.expected_share_pct, 0)}`} />
        <small>{value(block.actual)} از {value(block.target)}{unit}</small>
      </span>
      <span className="target-stat"><small>تحقق هدف</small><b>{percent(block.attainment_pct, 0)}</b></span>
      <span className="target-stat"><small>نسبت به برنامه</small><b>{percent(block.pace_pct, 0)}</b></span>
      <span className="target-stat"><small>لازم در هر ماه</small><b>{value(block.required_per_month)}</b></span>
      <Icon name="chevron" size={18} />
    </PageLink>
  );
}

const VIEWS = [
  { value: "now", label: "وضعیت امروز" },
  { value: "months", label: "ماه به ماه" },
  { value: "report", label: "گزارش ماه" },
  { value: "table", label: "جدول ترکیبی" },
];

export function Targets() {
  const [view, setView] = useUrlOption("view", "now");
  const switcher = <div className="view-row"><Segmented label="نمای هدف" value={view} onChange={setView} options={VIEWS} /></div>;
  if (view === "months") return <TargetMonths switcher={switcher} />;
  if (view === "report") return <TargetReport switcher={switcher} />;
  if (view === "table") return <TargetGrid switcher={switcher} />;
  return <TargetsNow switcher={switcher} />;
}

function TargetsNow({ switcher }: { switcher: ReactNode }) {
  const { me } = useApp();
  const { filters } = useFilters();
  const [measure, setMeasure] = useMeasure();
  const [dim, setDim] = useUrlOption("dims", "target_unit") as [TargetDim, (v: string) => void];
  const [status, setStatus] = useUrlOption("status", "");
  const base = { year: filters.year, month: filters.month };
  const company = useApi<AttainmentResponse>("targets/attainment/", { ...base, dims: "company" });
  const list = useApi<AttainmentResponse>("targets/attainment/", { ...base, dims: dim });

  const companyResult = company.data?.results[0];
  const rows = (list.data?.results ?? []).filter((r) => blockOf(r, measure));
  const count = (s: string) => rows.filter((r) => blockOf(r, measure)!.status === s).length;
  // A status left over from another tab must not hide every row.
  const chosen = count(status) > 0 ? status : "";
  const visible = chosen ? rows.filter((r) => blockOf(r, measure)!.status === chosen) : rows;
  const scale = pickMoneyScale([companyResult?.amount?.target, ...rows.map((r) => r.amount?.target)]);
  const year = faDigits(company.data?.year ?? "");
  const period = filters.month ? `${MONTHS[Number(filters.month) - 1]} ${year}` : `سال ${year}`;
  const daysLeft = companyResult?.days_left ?? rows[0]?.days_left;
  // Only the period applies here; the row links keep it and drop filters this page does not show.
  const periodFilters = Object.fromEntries(Object.entries(filters).filter(([k]) => k === "year" || k === "month"));

  return (
    <>
      <PageHead title="هدف و عملکرد">
        {company.data && <>{period}، داده تا {faDate(company.data.as_of)}{daysLeft ? `، ${faNumber(daysLeft)} روز مانده` : ""}</>}
      </PageHead>
      <form className="filterbar" onSubmit={(e) => e.preventDefault()} aria-label="فیلترها">
        <PeriodPills wholeYear="هدف سالانه" />
        <Segmented label="مبلغ یا مقدار" value={measure} onChange={setMeasure}
          options={[{ value: "amount", label: "مبلغ" }, { value: "quantity", label: "مقدار" }]} />
      </form>
      {switcher}

      <div className="stack">
        {company.error && <ErrorBox message={company.error} />}
        {company.loading ? <Loading height={200} /> : companyResult ? <Hero result={companyResult} measure={measure} scale={scale} />
          : !company.error && <Empty>{me && !me.company_target ? "هدف کل شرکت برای شما باز نیست. مدیر سامانه می‌تواند آن را باز کند." : <NoTargets what="هدف کل شرکت" />}</Empty>}

        <Card title="چه کسی عقب است و چه کسی جلو؟"
          unit={`عقب‌مانده‌ترین‌ها اول${measure === "amount" ? `؛ مبالغ به ${scale.label}` : ""}`}>
          <Tabs value={dim} onChange={setDim} options={DIM_TABS} />
          {list.error && <ErrorBox message={list.error} />}
          {list.loading ? <Loading height={300} /> : rows.length === 0 ? !list.error && (
            <Empty><NoTargets what={`هدف ${measure === "amount" ? "مبلغی" : "مقداری"} در این بخش`} /></Empty>
          ) : (
            <>
              <div className="list-tools">
                <div className="status-chips" role="group" aria-label="وضعیت">
                  <button type="button" aria-pressed={!chosen} onClick={() => setStatus("")}>همه ({faNumber(rows.length)})</button>
                  {STATUSES.filter((s) => count(s) > 0).map((s) => (
                    <button key={s} type="button" aria-pressed={chosen === s} onClick={() => setStatus(s)}>
                      <span className={`status ${s}`}><span className="dot" aria-hidden="true" /></span>{STATUS_LABEL[s]} ({faNumber(count(s))})
                    </button>
                  ))}
                </div>
                <div className="legend">
                  <span><i className="sw-fill" />فروش تا امروز</span>
                  <span><i className="sw-track" />هدف کامل</span>
                  <span><i className="sw-exp" />باید تا امروز</span>
                </div>
              </div>
              <div className="target-list">
                {visible.map((r) => <Row key={r.label} result={r} dim={dim} measure={measure} scale={scale} filters={periodFilters} />)}
              </div>
              <p className="muted small">«نسبت به برنامه» یعنی فروش تا امروز چند درصد فروشی است که تا امروز انتظار می‌رفت. ۱۰۰٪ یعنی درست طبق برنامه. اگر همین روند ادامه پیدا کند، پایان دوره هم همین درصد از هدف محقق می‌شود.</p>
            </>
          )}
        </Card>
      </div>
    </>
  );
}
