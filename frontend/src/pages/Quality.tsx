import type { DataQualityResponse } from "../api";
import { Card, Empty, ErrorBox, Loading } from "../components/bits";
import { useApp } from "../context";
import { faNumber } from "../format";
import { useApi } from "../hooks";

const SEVERITY = {
  error: { icon: "⛔", label: "خطا", className: "behind" },
  warning: { icon: "⚠️", label: "هشدار", className: "close" },
  info: { icon: "ℹ️", label: "اطلاع", className: "no_data" },
} as const;

export function Quality() {
  const { me } = useApp();
  const report = useApi<DataQualityResponse>("data-quality/");
  const batch = report.data?.batch;
  return (
    <>
      <div className="page-head">
        <h1>کیفیت داده</h1>
        <span className="sub">نتیجه بررسی آخرین ورود داده</span>
      </div>
      {report.error && <ErrorBox message={report.error} />}
      {report.loading ? <Loading height={200} /> : !batch ? (
        <Empty>هنوز داده‌ای وارد نشده است.</Empty>
      ) : (
        <div className="stack">
          <Card title={`${batch.source} — ${batch.status_label}`}>
            <div className="facts">
              <div className="fact"><span>ردیف خوانده‌شده</span><b>{faNumber(batch.rows_read)}</b></div>
              <div className="fact"><span>ردیف بارگذاری‌شده</span><b>{faNumber(batch.rows_loaded)}</b></div>
              <div className="fact"><span>ردیف ردشده</span><b>{faNumber(batch.rows_rejected)}</b></div>
              <div className="fact"><span>زمان</span><b>{batch.finished_at ? new Date(batch.finished_at).toLocaleString("fa-IR") : "—"}</b></div>
            </div>
            {me?.can_admin && (
              <p className="small"><a href={`/admin/ingest/importbatch/${batch.id}/change/`}>جزئیات در پنل مدیریت</a> · <a href="/admin/ingest/importbatch/add/">ورود داده تازه</a></p>
            )}
          </Card>
          <Card title="موارد">
            {report.data!.issues.length === 0 ? <Empty>موردی گزارش نشده است.</Empty> : (
              <div className="table-wrap">
                <table className="data">
                  <thead><tr><th>شدت</th><th>شرح</th><th className="num">تعداد</th><th>نمونه‌ها</th></tr></thead>
                  <tbody>
                    {report.data!.issues.map((issue, i) => (
                      <tr key={i}>
                        <td><span className={`status ${SEVERITY[issue.severity].className}`}>{SEVERITY[issue.severity].icon} {SEVERITY[issue.severity].label}</span></td>
                        <td style={{ whiteSpace: "normal" }}>{issue.message}</td>
                        <td className="num">{faNumber(issue.count)}</td>
                        <td style={{ whiteSpace: "normal" }} className="muted small">{issue.samples.slice(0, 5).join("، ")}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </Card>
        </div>
      )}
    </>
  );
}
