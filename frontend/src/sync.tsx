// Refreshing the data from Rahkaran: the button in the top bar and its report on the data quality page.
import { useEffect, useRef, useState, useSyncExternalStore } from "react";

import { get, post, type SyncState } from "./api";
import { Card, Dialog } from "./components/bits";
import { Icon } from "./components/Icon";
import { useApp } from "./context";
import { columnValue, faDigits, faMoment, faNumber, MONTHS, pickMoneyScale, signed } from "./format";
import { refreshData } from "./hooks";

const POLL_RUNNING = 5_000;
// The scheduler refreshes on its own; an open tab notices within this time.
const POLL_IDLE = 5 * 60_000;
const DONE_SHOWN = 6_000;

// One state for the whole app, so the button and the page never disagree.
let state: SyncState | null = null;
const listeners = new Set<() => void>();

function setSync(next: SyncState) {
  const before = state;
  state = next;
  listeners.forEach((listener) => listener());
  if (before && next.last_success && next.last_success !== before.last_success) refreshData();
}

function useSync(): SyncState | null {
  return useSyncExternalStore((listener) => {
    listeners.add(listener);
    return () => void listeners.delete(listener);
  }, () => state);
}

export function SyncButton() {
  const sync = useSync();
  const [message, setMessage] = useState<string | null>(null);
  const [done, setDone] = useState(false);
  const [sending, setSending] = useState(false);
  const asked = useRef(false); // only the person who pressed the button is told how it ended
  const running = !!sync?.running;
  const known = !!sync;

  useEffect(() => {
    let alive = true;
    const load = () => get<SyncState>("sync/").then((s) => alive && setSync(s)).catch(() => undefined);
    if (!known) void load();
    // Without the endpoint or the connection there is nothing to follow.
    if (known && !sync.configured) return;
    const timer = known ? setInterval(() => !document.hidden && void load(), running ? POLL_RUNNING : POLL_IDLE) : undefined;
    return () => {
      alive = false;
      clearInterval(timer);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [known, running, sync?.configured]);

  useEffect(() => {
    if (running || !asked.current || !sync) return;
    asked.current = false;
    if (sync.last_error) {
      setMessage(sync.last_error);
      return;
    }
    setDone(true);
    const timer = setTimeout(() => setDone(false), DONE_SHOWN);
    return () => clearTimeout(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [running]);

  if (!sync?.configured) return null;

  async function start() {
    if (!sync!.can_refresh) {
      setMessage(sync!.reason);
      return;
    }
    setSending(true);
    try {
      const next = await post<SyncState>("sync/");
      asked.current = !!next.running;
      setSync(next);
    } catch (error) {
      setMessage((error as Error).message);
    } finally {
      setSending(false);
    }
  }

  const busy = running || sending;
  const label = busy ? (sync.running?.status === "pending" ? "در نوبت به‌روزرسانی" : "در حال به‌روزرسانی") : "به‌روزرسانی";
  const failed = !busy && !!sync.last_error;
  return (
    <>
      <span role="status">{done && <span className="sync-done">داده به‌روز شد</span>}</span>
      <button type="button" className={`icon-btn${busy ? " sync-busy" : ""}${failed ? " sync-failed" : ""}`} disabled={busy} onClick={start}
        aria-label={failed ? `${label}؛ آخرین بار انجام نشد` : label}
        title={failed ? "آخرین به‌روزرسانی انجام نشد" : sync.last_success ? `آخرین به‌روزرسانی از راهکاران: ${faMoment(sync.last_success)}` : label}>
        <Icon name={failed ? "alert" : "refresh"} /> <span className="wide-only">{label}</span>
      </button>
      {message && (
        <Dialog title="به‌روزرسانی از راهکاران" onClose={() => setMessage(null)}>
          <p>{message}</p>
          {sync.last_success && <p className="muted small">آخرین به‌روزرسانی موفق: {faMoment(sync.last_success)}</p>}
        </Dialog>
      )}
    </>
  );
}

/** Is the connection working, and do the months agree with Rahkaran? */
export function SyncCard() {
  const sync = useSync();
  const { me } = useApp();
  if (!sync?.configured) return null;
  const check = sync.reconciliation;
  const differing = check?.differing ?? [];
  const scale = pickMoneyScale(differing.map((d) => d.net_ex_tax_diff));
  const largest = Math.max(0, ...differing.map((d) => Math.abs(d.net_ex_tax_diff)));
  const trouble = !sync.worker_alive || !!sync.last_error;
  const verdict = trouble ? { tone: "error", icon: "error", text: sync.last_error ? "آخرین به‌روزرسانی از راهکاران انجام نشد" : "به‌روزرسانی خودکار خاموش است" } as const
    : differing.length ? { tone: "warning", icon: "alert", text: `${faNumber(differing.length)} ماه با راهکاران یکی نیست` } as const
    : check ? { tone: "ok", icon: "check", text: "داده با راهکاران یکی است" } as const
    : { tone: "ok", icon: "info", text: "اتصال به راهکاران برقرار است" } as const;
  return (
    <Card>
      <div className={`verdict ${verdict.tone}`}>
        <Icon name={verdict.icon} size={32} />
        <div className="sync-text">
          <h2>{verdict.text}</h2>
          <p className="muted">
            {sync.last_success ? `آخرین به‌روزرسانی موفق: ${faMoment(sync.last_success)}` : "هنوز به‌روزرسانی موفقی انجام نشده است"}
            {check?.checked_at && `؛ آخرین مقایسه ${faNumber(check.months)} ماه: ${faMoment(check.checked_at)}`}
          </p>
        </div>
        {me?.can_admin && <div className="verdict-actions"><a className="btn" href="/admin/ingest/importbatch/">همه به‌روزرسانی‌ها</a></div>}
      </div>
      {trouble && (
        <div className="sync-lines">
          {sync.last_error && <p>{sync.last_error}</p>}
          {!sync.worker_alive && <p>برنامه زمان‌بند روی سرور پاسخ نمی‌دهد. تا روشن شدن آن، داده به‌روز نمی‌شود. به مدیر سامانه خبر دهید.</p>}
        </div>
      )}
      {differing.length > 0 && (
        <>
          <p className="muted small">عدد مثبت یعنی سامانه بیشتر از راهکاران دارد.</p>
          <div className="table-wrap">
            <table className="data">
              <thead><tr><th scope="col">ماه</th><th scope="col">وضعیت</th><th scope="col" className="num">اختلاف تعداد قلم</th><th scope="col" className="num">اختلاف خالص بدون مالیات ({scale.label})</th></tr></thead>
              <tbody>
                {differing.map((d) => (
                  <tr key={`${d.year}-${d.month}`}>
                    <th scope="row">{MONTHS[d.month - 1]} {faDigits(d.year)}</th>
                    <td>{d.status_label}</td>
                    <td className="num">{signed(faNumber(Math.abs(d.rows_diff)), d.rows_diff)}</td>
                    <td className="num">{signed(columnValue(Math.abs(d.net_ex_tax_diff), "rial", scale, largest), d.net_ex_tax_diff)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}
    </Card>
  );
}
