import { useEffect, type ReactNode } from "react";

import type { MetricDef } from "../api";
import { changeDirection, changeText, type Direction } from "../format";
import { Icon } from "./Icon";

/** A change against last year. `words` spells out the direction («کمتر از پارسال»). */
export function Delta({ change, higherIsBetter = true, words = false, neutral = false }: {
  change: number | null | undefined; higherIsBetter?: boolean; words?: boolean;
  /** For a change that is neither good nor bad in itself, such as a price. */
  neutral?: boolean;
}) {
  const direction: Direction = neutral ? "flat" : changeDirection(change, higherIsBetter);
  const known = change !== null && change !== undefined;
  const moved = known && Math.abs(change) >= 0.05;
  const word = !known ? "پارسال داده‌ای نبود" : !moved ? "نسبت به پارسال" : change > 0 ? "بیشتر از پارسال" : "کمتر از پارسال";
  return (
    <span className={`delta ${direction}`} title={word}>
      {known || !words ? changeText(change) : ""}
      {words ? <span className="delta-words"> {word}</span> : <span className="visually-hidden"> {word}</span>}
    </span>
  );
}

export const STATUS_LABEL = { ahead: "جلوتر از برنامه", close: "نزدیک برنامه", behind: "عقب از برنامه", no_data: "بدون داده" };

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
  return (
    <div className="notice error" role="alert">
      <Icon name="error" />
      <span>خطا در دریافت داده: {message}</span>
      <button type="button" className="link-btn" onClick={() => window.location.reload()}>تلاش دوباره</button>
    </div>
  );
}

export function Empty({ children }: { children: ReactNode }) {
  return <div className="notice"><Icon name="info" /><span>{children}</span></div>;
}

export function PageHead({ title, children }: { title: string; children?: ReactNode }) {
  useEffect(() => {
    document.title = `${title} | تحلیل فروش`;
  }, [title]);
  return (
    <div className="page-head">
      <h1>{title}</h1>
      {children && <span className="sub">{children}</span>}
    </div>
  );
}

export function Card({ title, unit, actions, className, children }: { title?: ReactNode; unit?: ReactNode; actions?: ReactNode; className?: string; children: ReactNode }) {
  return (
    <section className={`card${className ? ` ${className}` : ""}`}>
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

/** A small dialog; Escape, the button and a click outside close it. */
export function Dialog({ title, onClose, children }: { title: string; onClose: () => void; children: ReactNode }) {
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);
  return (
    <div className="popover-backdrop" onClick={onClose}>
      <div className="popover" role="dialog" aria-modal="true" aria-label={title} onClick={(e) => e.stopPropagation()}>
        <h3>{title}</h3>
        {children}
        <button type="button" className="icon-btn" onClick={onClose} autoFocus>بستن</button>
      </div>
    </div>
  );
}

/** The definition of a metric, shown when a number is clicked. */
export function MetricInfo({ metric, onClose, extra }: { metric: Pick<MetricDef, "label" | "description">; onClose: () => void; extra?: ReactNode }) {
  return <Dialog title={metric.label} onClose={onClose}><p>{metric.description}</p>{extra}</Dialog>;
}
