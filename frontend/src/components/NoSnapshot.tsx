import { useApp } from "../context";
import { Icon } from "./Icon";

/** Receivables or stock before the first file was loaded, or for someone who may not see them. */
export function NoSnapshot({ what, admin, limited }: { what: string; admin: string; limited?: boolean }) {
  const { me } = useApp();
  return (
    <div className="card welcome">
      <Icon name="info" size={36} />
      <h2>{limited ? `${what} فقط برای کل شرکت است` : `هنوز ${what} وارد نشده است`}</h2>
      {limited ? <p className="muted">این داده به تفکیک شعبه نیست، پس فقط کسانی آن را می‌بینند که به همه داده‌ها دسترسی دارند.</p>
        : me?.can_admin ? <a className="btn primary" href={`/admin/warehouse/${admin}/import/`}>بارگذاری از اکسل</a>
          : <p className="muted">مدیر سامانه می‌تواند فایل آن را بارگذاری کند.</p>}
    </div>
  );
}
