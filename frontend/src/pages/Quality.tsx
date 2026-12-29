import type { DataQualityResponse } from "../api";
import { Card, Empty, ErrorBox, Loading, PageHead } from "../components/bits";
import { Icon } from "../components/Icon";
import { useApp } from "../context";
import { faMoment, faNumber } from "../format";
import { useApi } from "../hooks";
import { SyncCard } from "../sync";

const SEVERITY = {
  error: { icon: "error", label: "خطا" },
  warning: { icon: "alert", label: "هشدار" },
  info: { icon: "info", label: "برای اطلاع" },
} as const;
const ORDER = ["error", "warning", "info"] as const;

export function Quality() {
  const { me } = useApp();
  const report = useApi<DataQualityResponse>("data-quality/");
  const batch = report.data?.batch;
  const issues = report.data?.issues ?? [];
  const errors = issues.filter((i) => i.severity === "error").length;
  const warnings = issues.filter((i) => i.severity === "warning").length;
  const failed = batch?.status === "failed";
  const verdict = failed ? { tone: "error", icon: "error", text: "آخرین ورود داده ناموفق بود" } as const
    : errors ? { tone: "error", icon: "error", text: `${faNumber(errors)} خطا باید برطرف شود` } as const
    : warnings ? { tone: "warning", icon: "alert", text: `داده وارد شده، ولی ${faNumber(warnings)} هشدار دارد` } as const
    : { tone: "ok", icon: "check", text: "داده سالم وارد شده است" } as const;

  return (
    <>
      <PageHead title="کیفیت داده">نتیجه بررسی آخرین ورود داده</PageHead>
      {report.error && <ErrorBox message={report.error} />}
      {report.loading ? <Loading height={200} /> : !batch ? !report.error && (
        <Empty>هنوز داده‌ای وارد نشده است.</Empty>
      ) : (
        <div className="stack">
          <Card>
            <div className={`verdict ${verdict.tone}`}>
              <Icon name={verdict.icon} size={32} />
              <div>
                <h2>{verdict.text}</h2>
                <p className="muted">
                  {batch.source}، {batch.status_label}
                  {batch.finished_at && `، ${faMoment(batch.finished_at)}`}
                </p>
              </div>
              {me?.can_admin && (
                <div className="verdict-actions">
                  <a className="btn primary" href="/admin/ingest/importbatch/add/">ورود داده تازه</a>
                  <a className="btn" href={`/admin/ingest/importbatch/${batch.id}/change/`}>جزئیات این ورود</a>
                </div>
              )}
            </div>
            <div className="facts">
              <div className="fact"><span>ردیف خوانده‌شده</span><b>{faNumber(batch.rows_read)}</b></div>
              <div className="fact"><span>ردیف بارگذاری‌شده</span><b>{faNumber(batch.rows_loaded)}</b></div>
              <div className="fact"><span>ردیف ردشده</span><b>{faNumber(batch.rows_rejected)}</b></div>
            </div>
          </Card>
          <SyncCard />
          <Card title="یافته‌ها" unit="مهم‌ترین‌ها اول">
            {issues.length === 0 ? <Empty>موردی گزارش نشده است.</Empty> : (
              <ul className="issues">
                {ORDER.flatMap((s) => issues.filter((i) => i.severity === s)).map((issue, i) => (
                  <li key={i} className={issue.severity}>
                    <Icon name={SEVERITY[issue.severity].icon} />
                    <div>
                      <span className="tag">{SEVERITY[issue.severity].label}</span>
                      <p>{issue.message}</p>
                      {issue.samples.length > 0 && <p className="muted small">نمونه: {issue.samples.slice(0, 5).join("، ")}</p>}
                    </div>
                    <b>{faNumber(issue.count)} مورد</b>
                  </li>
                ))}
              </ul>
            )}
          </Card>
        </div>
      )}
    </>
  );
}
