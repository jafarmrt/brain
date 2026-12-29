import { useState } from "react";

import { useApp } from "../context";
import { dimensionLabel, filterValueLabel } from "../dimensions";
import { faDigits, faNumber, MONTHS } from "../format";
import { FILTER_KEYS, useFilters } from "../hooks";
import { Icon } from "./Icon";

const PERIOD = ["year", "month"];
/** Filters with their own drop-down; the rest are set by opening a row and appear only as chips. */
const IN_BAR = ["org", "channel", "target_unit", "product_group", "kind"];
const KIND_LABEL: Record<string, string> = { product: "کالا", service: "خدمات", all: "کالا و خدمات" };

/** A drop-down that carries its own label, so the whole bar fits on one line. */
export function PillSelect({ label, value, onChange, active, children }: {
  label: string; value: string; onChange: (value: string) => void; active?: boolean; children: React.ReactNode;
}) {
  return (
    <label className={`pill${active ? " active" : ""}`}>
      <span>{label}</span>
      <select value={value} onChange={(e) => onChange(e.target.value)}>{children}</select>
    </label>
  );
}

export function PeriodPills({ wholeYear = "کل سال", yearOnly = false }: { wholeYear?: string; yearOnly?: boolean }) {
  const { options } = useApp();
  const { filters, update } = useFilters();
  const latest = String(options?.years.at(-1) ?? "");
  return (
    <>
      <PillSelect label="سال" value={filters.year ?? latest} active={!!filters.year} onChange={(v) => update({ year: v === latest ? null : v })}>
        {[...(options?.years ?? [])].reverse().map((y) => <option key={y} value={y}>{faDigits(y)}</option>)}
      </PillSelect>
      {!yearOnly && <PillSelect label="ماه" value={filters.month ?? ""} active={!!filters.month} onChange={(v) => update({ month: v })}>
        <option value="">{wholeYear}</option>
        {MONTHS.map((m, i) => <option key={m} value={i + 1}>{m}</option>)}
      </PillSelect>}
    </>
  );
}

/**
 * One line of filters shared by every page; values live in the URL.
 * On a phone only the period stays in view and the rest opens with a button.
 */
export function FilterBar({ showPeriod = true, showChips = true }: { showPeriod?: boolean; showChips?: boolean }) {
  const { options } = useApp();
  const { filters, update, clear } = useFilters();
  const [open, setOpen] = useState(false);
  const orgs = [...new Set(options?.sales_orgs.map((s) => s.org))];
  const channels = [...new Set(options?.sales_orgs.filter((s) => !filters.org || s.org === filters.org).map((s) => s.channel))];
  const active = FILTER_KEYS.filter((k) => filters[k] && !PERIOD.includes(k));
  const clearable = active.length > 0 || (showPeriod && PERIOD.some((k) => filters[k]));

  return (
    <form className={`filterbar${open ? " open" : ""}`} onSubmit={(e) => e.preventDefault()} aria-label="فیلترها">
      {showPeriod && <PeriodPills />}
      <button type="button" className="pill filter-toggle" aria-expanded={open} onClick={() => setOpen(!open)}>
        <Icon name="filter" size={18} /> فیلترها{active.length > 0 && ` (${faNumber(active.length)})`}
      </button>
      <div className="more-filters">
        <PillSelect label="شعبه" value={filters.org ?? ""} active={!!filters.org} onChange={(v) => update({ org: v, channel: null, section: null })}>
          <option value="">همه</option>
          {orgs.map((o) => <option key={o} value={o}>{o}</option>)}
        </PillSelect>
        <PillSelect label="کانال" value={filters.channel ?? ""} active={!!filters.channel} onChange={(v) => update({ channel: v, section: null })}>
          <option value="">همه</option>
          {channels.map((c) => <option key={c} value={c}>{c}</option>)}
        </PillSelect>
        <PillSelect label="واحد فروش" value={filters.target_unit ?? ""} active={!!filters.target_unit} onChange={(v) => update({ target_unit: v })}>
          <option value="">همه</option>
          {options?.target_units.map((u) => <option key={u.id} value={u.id}>{u.name}</option>)}
        </PillSelect>
        <PillSelect label="گروه کالا" value={filters.product_group ?? ""} active={!!filters.product_group} onChange={(v) => update({ product_group: v })}>
          <option value="">همه</option>
          {options?.product_groups.map((g) => <option key={g.id} value={g.id}>{g.name}</option>)}
        </PillSelect>
        <PillSelect label="نوع" value={filters.kind ?? "product"} active={!!filters.kind} onChange={(v) => update({ kind: v === "product" ? null : v })}>
          {Object.entries(KIND_LABEL).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
        </PillSelect>
      </div>
      {clearable && <button type="button" className="link-btn" onClick={clear}>پاک کردن فیلترها</button>}
      {showChips && active.length > 0 && (
        <div className="chips">
          {active.map((k) => {
            const text = k === "kind" ? KIND_LABEL[filters[k]] ?? filters[k] : filterValueLabel(k, filters[k], options);
            return (
              // Drop-down filters are already visible on a wide screen; there the chip would only repeat them.
              <button key={k} type="button" className={`chip${IN_BAR.includes(k) ? " phone-only" : ""}`} onClick={() => update({ [k]: null })}
                aria-label={`حذف فیلتر ${text}`}>
                {k === "kind" ? "نوع" : dimensionLabel(k)}: <b>{text}</b> <Icon name="close" size={14} />
              </button>
            );
          })}
        </div>
      )}
    </form>
  );
}
