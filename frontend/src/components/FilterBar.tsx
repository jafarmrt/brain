import { useApp } from "../context";
import { faDigits, MONTHS } from "../format";
import { useFilters } from "../hooks";
import { Segmented } from "./bits";

const LEVEL_LABELS: Record<string, string> = {
  level1: "سطح یک", level2: "سطح دو", level3: "سطح سه", level4: "سطح چهار",
  agent: "واسط", customer: "مشتری", city: "شهر", product: "کالا", section: "بخش",
};

/** One row of filters shared by every page; values live in the URL. */
export function FilterBar({ showPeriod = true, showKind = true }: { showPeriod?: boolean; showKind?: boolean }) {
  const { options } = useApp();
  const { filters, update, clear } = useFilters();
  const orgs = [...new Set(options?.sales_orgs.map((s) => s.org))];
  const channels = [...new Set(options?.sales_orgs.filter((s) => !filters.org || s.org === filters.org).map((s) => s.channel))];
  const latestYear = options?.years.at(-1);
  const extra = Object.keys(LEVEL_LABELS).filter((k) => filters[k]);

  return (
    <form className="filterbar" onSubmit={(e) => e.preventDefault()} aria-label="فیلترها">
      {showPeriod && (
        <>
          <label className="field">
            <span>سال</span>
            <select value={filters.year ?? String(latestYear ?? "")} onChange={(e) => update({ year: e.target.value === String(latestYear) ? null : e.target.value })}>
              {[...(options?.years ?? [])].reverse().map((y) => <option key={y} value={y}>{faDigits(y)}</option>)}
            </select>
          </label>
          <label className="field">
            <span>ماه</span>
            <select value={filters.month ?? ""} onChange={(e) => update({ month: e.target.value })}>
              <option value="">کل سال (تا امروز)</option>
              {MONTHS.map((m, i) => <option key={m} value={i + 1}>{m}</option>)}
            </select>
          </label>
        </>
      )}
      <label className="field">
        <span>شعبه</span>
        <select value={filters.org ?? ""} onChange={(e) => update({ org: e.target.value, channel: null, section: null })}>
          <option value="">همه</option>
          {orgs.map((o) => <option key={o} value={o}>{o}</option>)}
        </select>
      </label>
      <label className="field">
        <span>کانال</span>
        <select value={filters.channel ?? ""} onChange={(e) => update({ channel: e.target.value, section: null })}>
          <option value="">همه</option>
          {channels.map((c) => <option key={c} value={c}>{c}</option>)}
        </select>
      </label>
      <label className="field">
        <span>واحد فروش</span>
        <select value={filters.target_unit ?? ""} onChange={(e) => update({ target_unit: e.target.value })}>
          <option value="">همه</option>
          {options?.target_units.map((u) => <option key={u.id} value={u.id}>{u.name}</option>)}
        </select>
      </label>
      <label className="field">
        <span>گروه کالا</span>
        <select value={filters.product_group ?? ""} onChange={(e) => update({ product_group: e.target.value })}>
          <option value="">همه</option>
          {options?.product_groups.map((g) => <option key={g.id} value={g.id}>{g.name}</option>)}
        </select>
      </label>
      {showKind && (
        <div className="field">
          <span>نوع</span>
          <Segmented
            label="کالا یا خدمات"
            value={(filters.kind ?? "product") as "product" | "service" | "all"}
            options={[{ value: "product", label: "کالا" }, { value: "service", label: "خدمات" }, { value: "all", label: "همه" }]}
            onChange={(v) => update({ kind: v === "product" ? null : v })}
          />
        </div>
      )}
      {extra.map((k) => (
        <button key={k} type="button" className="chip" onClick={() => update({ [k]: null })} title="حذف این فیلتر">
          {LEVEL_LABELS[k]}: {filters[k]} ✕
        </button>
      ))}
      {Object.keys(filters).length > 0 && (
        <button type="button" className="link-btn" onClick={clear}>پاک کردن فیلترها</button>
      )}
    </form>
  );
}
