import { useEffect, useState, type ReactNode } from "react";

import type { MetricDef } from "../api";
import { changeDirection, changeText, type Direction } from "../format";

export function Delta({ change, higherIsBetter = true, label }: { change: number | null | undefined; higherIsBetter?: boolean; label?: string }) {
  const direction: Direction = changeDirection(change, higherIsBetter);
  const meaning = direction === "good" ? "بهتر" : direction === "bad" ? "بدتر" : "بدون تغییر";
  return (
    <span className={`delta ${direction}`} title={label ? `${label} — ${meaning}` : meaning}>
      {changeText(change)}
    </span>
  );
}

const STATUS_LABEL = { ahead: "جلوتر از برنامه", close: "نزدیک برنامه", behind: "عقب از برنامه", no_data: "بدون داده" };

export function Status({ status }: { status: keyof typeof STATUS_LABEL }) {
  return (
    <span className={`status ${status}`}>
      <span className="dot" aria-hidden="true" />
      {STATUS_LABEL[status]}
    </span>
  );
}

export function Loading({ height = 120 }: { height?: number }) {
  return <div className="skeleton" style={{ minHeight: height }} aria-label="در حال بارگذاری" />;
}

export function ErrorBox({ message }: { message: string }) {
  return <div className="notice error" role="alert">خطا در دریافت داده: {message}</div>;
}

export function Empty({ children }: { children: ReactNode }) {
  return <div className="notice">{children}</div>;
}

export function Card({ title, unit, actions, children }: { title?: ReactNode; unit?: string; actions?: ReactNode; children: ReactNode }) {
  return (
    <section className="card">
      {(title || actions) && (
        <div className="card-head">
          <div>
            {title && <h2>{title}</h2>}
            {unit && <span className="unit">{unit}</span>}
          </div>
          {actions}
        </div>
      )}
      {children}
    </section>
  );
}

export function Segmented<T extends string>({ value, options, onChange, label }: {
  value: T; options: { value: T; label: string }[]; onChange: (v: T) => void; label: string;
}) {
  return (
    <div className="segmented" role="group" aria-label={label}>
      {options.map((o) => (
        <button key={o.value} type="button" aria-pressed={o.value === value} onClick={() => onChange(o.value)}>
          {o.label}
        </button>
      ))}
    </div>
  );
}

export function Tabs<T extends string>({ value, options, onChange }: {
  value: T; options: { value: T; label: string }[]; onChange: (v: T) => void;
}) {
  return (
    <div className="tabs" role="tablist">
      {options.map((o) => (
        <button key={o.value} type="button" role="tab" aria-selected={o.value === value} onClick={() => onChange(o.value)}>
          {o.label}
        </button>
      ))}
    </div>
  );
}

/** The definition of a metric, shown when a number is clicked. */
export function MetricInfo({ metric, onClose, extra }: { metric: MetricDef; onClose: () => void; extra?: ReactNode }) {
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);
  return (
    <div className="popover-backdrop" onClick={onClose}>
      <div className="popover" role="dialog" aria-modal="true" aria-label={metric.label} onClick={(e) => e.stopPropagation()}>
        <h3>{metric.label}</h3>
        <p>{metric.description}</p>
        {extra}
        <button type="button" className="icon-btn" onClick={onClose} autoFocus>بستن</button>
      </div>
    </div>
  );
}

export function useToggle(initial = false): [boolean, () => void, (v: boolean) => void] {
  const [value, setValue] = useState(initial);
  return [value, () => setValue((v) => !v), setValue];
}
