import type { StockResponse, StockRow } from "../api";
import { Card, ErrorBox, Loading, PageHead } from "../components/bits";
import { Icon } from "../components/Icon";
import { LongList } from "../components/LongList";
import { NoSnapshot } from "../components/NoSnapshot";
import { dimensionLabel } from "../dimensions";
import { columnValue, faDate, faNumber, money, percent, pickMoneyScale, pickRowScale } from "../format";
import { useApi, useFilters, useUrlOption } from "../hooks";

const LEVELS = ["level0", "level1", "level2", "level3", "level4"];

/** What the status means with the limits set in the admin panel. */
function ruleText(status: string, { stale_days, dead_days }: StockResponse["rules"]): string {
  if (status === "never") return `هیچ تاریخ فروشی ندارد و بیش از ${faNumber(stale_days)} روز است که در انبار است.`;
  if (status === "dead") return `بیش از ${faNumber(dead_days)} روز است فروش نداشته.`;
  if (status === "slow") return `بین ${faNumber(stale_days)} تا ${faNumber(dead_days)} روز است فروش نداشته.`;
  if (status === "arrived") return `در ${faNumber(stale_days)} روز اخیر به انبار رسیده و هنوز فروش نداشته است.`;
  if (status === "moving") return `در ${faNumber(stale_days)} روز اخیر فروش داشته است.`;
  return "همه کالاهای این فهرست، از بیشترین مبلغ.";
}

export function Inventory() {
  const { filters, update } = useFilters();
  const [status, setStatus] = useUrlOption("status", "");
  const levels = LEVELS.filter((l) => filters[l]);
  const stock = useApi<StockResponse>("stock/", { ...Object.fromEntries(levels.map((l) => [l, filters[l]])), status });
  const data = stock.data;
  if (data && !data.as_of) return <><PageHead title="موجودی" /><NoSnapshot what="موجودی انبار" admin="stockitem" limited={data.limited} /></>;

  const scale = pickMoneyScale([data?.idle.value]);
  const tileScale = pickRowScale([data?.value]);
  const rows = data?.rows ?? [];
  const largest = rows[0]?.value ?? 0;
  const labels = Object.fromEntries((data?.statuses ?? []).map((s) => [s.name, s.label]));
  const groups = data?.groups.filter((g) => g.value > 0) ?? [];
  const largestGroup = groups[0]?.value ?? 0;
  const [never, dead] = data?.statuses ?? [];

  return (
    <>
      <PageHead title="موجودی">{data && <>موجودی انبار در {faDate(data.as_of!)}</>}</PageHead>
      {levels.length > 0 && (
        <div className="filterbar"><div className="chips">
          {levels.map((l) => (
            <button key={l} type="button" className="chip" onClick={() => update({ [l]: null })} aria-label={`حذف فیلتر ${filters[l]}`}>
              {dimensionLabel(l)}: <b>{filters[l]}</b> <Icon name="close" size={14} />
            </button>
          ))}
        </div></div>
      )}
      {stock.error && <ErrorBox message={stock.error} />}
      <div className="stack">
        {!data && stock.loading && <Loading height={420} />}
        {data && (
          <>
            <div className="verdict-line">
              <h2>{data.idle.value ? `${money(data.idle.value, scale)} ${scale.label} کالا خوابیده است` : "کالای راکدی در این فهرست نیست"}</h2>
              {data.idle.value > 0 && (
                <p className="muted">
                  {faNumber(data.idle.count)} کالا بیش از {faNumber(data.rules.dead_days)} روز فروش نداشته‌اند ({money(dead.value, tileScale)} {tileScale.label}) یا اصلاً سابقه فروش ندارند ({money(never.value, tileScale)}). این {percent(data.idle.pct, 0)} مبلغ این فهرست است.
                </p>
              )}
            </div>
            {!data.whole && (
              <div className="notice warning"><Icon name="alert" /><span>این فهرست همه انبار نیست. هیچ کالایی در آن نیست که در {faNumber(data.rules.stale_days)} روز اخیر فروش داشته باشد؛ پس مبلغ کل انبار و کالاهای رو به اتمام از آن درنمی‌آید.</span></div>
            )}
            <div className="grid kpis" role="group" aria-label="وضعیت کالا">
              {data.statuses.filter((s) => s.count > 0 || s.name === status).map((s) => (
                <button key={s.name} type="button" className={`card kpi pick stock-${s.name}`} aria-pressed={status === s.name}
                  onClick={() => setStatus(status === s.name ? "" : s.name)}>
                  <span className="label"><span><i className="dot" aria-hidden="true" /> {s.label}</span></span>
                  <span className="value">{money(s.value, tileScale)}<span className="u">{tileScale.label}</span></span>
                  <span className="prev">{faNumber(s.count)} کالا</span>
                </button>
              ))}
            </div>
            {groups.length > 0 && (
              <Card title="پول در کدام کالاهاست؟" unit={`${dimensionLabel(data.by)}، مبالغ به ${tileScale.label}${status ? `؛ فقط «${labels[status]}»` : ""}`}
                actions={!status && <div className="legend"><span><i className="sw-fill idle" />راکد یا بدون سابقه فروش</span><span><i className="sw-prev" />بقیه</span></div>}>
                <div className="age-rows stock-groups">
                  {groups.slice(0, 10).map((g) => {
                    const body = (
                      <>
                        <span>{g.label}</span>
                        <span className="bar"><i className="idle" style={{ width: `${(g.idle_value / largestGroup) * 100}%` }} /><i className="rest" style={{ width: `${((g.value - g.idle_value) / largestGroup) * 100}%` }} /></span>
                        <b>{money(g.value, tileScale)}</b>
                        <small>{faNumber(g.count)} کالا</small>
                      </>
                    );
                    return g.filter && !filters[data.by] ? <button key={g.label} type="button" onClick={() => update(g.filter!)}>{body}</button> : <div key={g.label}>{body}</div>;
                  })}
                </div>
                {groups.length > 10 && <p className="muted small">و {faNumber(groups.length - 10)} مورد دیگر</p>}
              </Card>
            )}
            <LongList<StockRow> title={status ? labels[status] : "همه کالاها"} loading={stock.loading} rows={rows} noun="کالا"
              unit={`${faNumber(data.count)} کالا؛ مبالغ به ${tileScale.label}`} intro={ruleText(status, data.rules)}
              empty="در این وضعیت کالایی نیست." searchLabel="نام، کد یا گروه کالا" search={(r) => `${r.name} ${r.code} ${r.group} ${r.brand}`}
              columns={[
                { label: "کالا", cell: (r) => r.name },
                { label: "مبلغ", num: true, main: true, cell: (r) => columnValue(r.value, "rial", tileScale, largest) },
                ...(status ? [] : [{ label: "وضعیت", cell: (r: StockRow) => labels[r.status] }]),
                { label: "موجودی", num: true, cell: (r) => faNumber(r.qty, 1) },
                { label: "واحد", cell: (r) => r.uom },
                { label: "آخرین فروش", cell: (r) => (r.last_sale ? faDate(r.last_sale) : "—") },
                { label: "آخرین ورود", cell: (r) => (r.last_in ? faDate(r.last_in) : "—") },
                { label: "گروه", cell: (r) => r.group || "نامشخص" },
              ]}
              csv={{
                name: `stock-${status || "all"}`,
                header: ["کد کالا", "کالا", "مشخصات فنی", "گروه", "برند", "وضعیت", "موجودی", "واحد سنجش", "موجودی سه ماه قبل", "مبلغ موجودی (ریال)", "آخرین فروش", "روز از آخرین فروش", "آخرین ورود"],
                cells: (r) => [r.code, r.name, r.spec, r.group, r.brand, labels[r.status], r.qty, r.uom, r.qty_before, r.value, r.last_sale, r.days_since_sale, r.last_in],
              }} />
            {(data.without_value > 0 || data.empty > 0) && (
              <p className="muted small">
                {data.without_value > 0 && `${faNumber(data.without_value)} کالا مبلغ ندارد (بیشتر نمونه و کاتالوگ یا کالای قیمت‌نخورده) و در جمع‌ها صفر حساب شده است. `}
                {data.empty > 0 && `${faNumber(data.empty)} کالا موجودی صفر دارد و نیامده است.`}
              </p>
            )}
          </>
        )}
      </div>
    </>
  );
}
