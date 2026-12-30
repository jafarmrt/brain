import { useEffect, useState, type ReactNode } from "react";
import { Link, Navigate, NavLink, Route, Routes, useLocation, useSearchParams } from "react-router-dom";

import { csrfToken, type PageKey } from "./api";
import { ErrorBox, Loading } from "./components/bits";
import { Icon, type IconName } from "./components/Icon";
import { useApp } from "./context";
import { faDate, faMoment } from "./format";
import { FILTER_KEYS } from "./hooks";
import { CustomerFile } from "./pages/CustomerFile";
import { Customers } from "./pages/Customers";
import { Drivers } from "./pages/Drivers";
import { Explore } from "./pages/Explore";
import { Inventory } from "./pages/Inventory";
import { Overview } from "./pages/Overview";
import { Quality } from "./pages/Quality";
import { Receivables } from "./pages/Receivables";
import { Rfm } from "./pages/Rfm";
import { Targets } from "./pages/Targets";
import { Trend } from "./pages/Trend";
import { SyncButton } from "./sync";

// The bottom bar of a phone has room for six; with more pages than that, `wide` ones move under «بیشتر».
const PHONE_ROOM = 6;
const NAV: { page: PageKey; to: string; label: string; short: string; icon: IconName; end?: boolean; wide?: boolean }[] = [
  { page: "overview", to: "/", label: "خلاصه", short: "خلاصه", icon: "home", end: true },
  { page: "targets", to: "/targets", label: "هدف و عملکرد", short: "هدف", icon: "target" },
  { page: "why", to: "/why", label: "علت تغییر فروش", short: "علت", icon: "reason" },
  { page: "customers", to: "/customers", label: "مشتریان", short: "مشتری", icon: "people" },
  { page: "rfm", to: "/rfm", label: "ارزش مشتریان", short: "ارزش", icon: "value", wide: true },
  { page: "receivables", to: "/receivables", label: "مطالبات", short: "مطالبات", icon: "wallet", wide: true },
  { page: "inventory", to: "/inventory", label: "موجودی", short: "موجودی", icon: "box", wide: true },
  { page: "trend", to: "/trend", label: "روند فروش", short: "روند", icon: "trend" },
  { page: "explore", to: "/explore", label: "تحلیل جزئیات", short: "جزئیات", icon: "explore", wide: true },
  { page: "quality", to: "/quality", label: "کیفیت داده", short: "داده", icon: "quality", wide: true },
];

type Theme = "auto" | "light" | "dark";

function readTheme(): Theme {
  try {
    return (localStorage.getItem("theme") as Theme) || "auto";
  } catch {
    return "auto";
  }
}

function useTheme(): [Theme, () => void] {
  const [theme, setTheme] = useState<Theme>(readTheme);
  useEffect(() => {
    if (theme === "auto") document.documentElement.removeAttribute("data-theme");
    else document.documentElement.setAttribute("data-theme", theme);
    try {
      localStorage.setItem("theme", theme);
    } catch {
      /* storage unavailable */
    }
  }, [theme]);
  const order: Theme[] = ["auto", "light", "dark"];
  return [theme, () => setTheme(order[(order.indexOf(theme) + 1) % order.length])];
}

const THEME: Record<Theme, { icon: IconName; label: string }> = {
  auto: { icon: "auto", label: "پوسته: مثل سیستم" },
  light: { icon: "sun", label: "پوسته: روشن" },
  dark: { icon: "moon", label: "پوسته: تیره" },
};

/** First run: there is nothing to chart yet, so say what to do next. */
function Welcome({ canAdmin }: { canAdmin: boolean }) {
  return (
    <div className="card welcome">
      <Icon name="bars" size={40} />
      <h1>هنوز داده‌ای برای نمایش نیست</h1>
      {canAdmin ? (
        <>
          <p className="muted">فایل اکسل فروش را وارد کنید تا نمودارها و هدف‌ها این‌جا دیده شوند.</p>
          <a className="btn primary" href="/admin/ingest/importbatch/add/">ورود داده</a>
        </>
      ) : <p className="muted">پس از ورود داده یا باز شدن داده یک شعبه یا واحد برای شما، گزارش‌ها این‌جا دیده می‌شوند. از مدیر سامانه بپرسید.</p>}
    </div>
  );
}

/** A page that is not open to this person. The first page then gives way to one that is. */
function Closed({ first }: { first?: string }) {
  const { pathname } = useLocation();
  if (pathname === "/" && first) return <Navigate to={first} replace />;
  return (
    <div className="card welcome">
      <h1>{first ? "این صفحه برای شما باز نیست" : "هنوز صفحه‌ای برای شما باز نشده است"}</h1>
      <p className="muted">مدیر سامانه می‌تواند دسترسی شما را تغییر دهد.</p>
      {first && <Link className="btn primary" to={first}>رفتن به صفحه اول</Link>}
    </div>
  );
}

export function App() {
  const { me, options, error, can } = useApp();
  const [theme, cycleTheme] = useTheme();
  const { pathname } = useLocation();
  const [search] = useSearchParams();
  // Keep the global filters when moving between pages.
  const carried = new URLSearchParams([...search.entries()].filter(([k]) => (FILTER_KEYS as readonly string[]).includes(k))).toString();
  const fresh = options?.freshness;
  const updated = fresh?.last_import ? `آخرین به‌روزرسانی: ${faMoment(fresh.last_import)}` : undefined;
  const nav = NAV.filter((item) => can(item.page));
  const more = nav.length > PHONE_ROOM ? nav.filter((item) => item.wide) : [];
  const [moreOpen, setMoreOpen] = useState(false);
  const guard = (page: PageKey, element: ReactNode) => (can(page) ? element : <Closed first={nav[0]?.to} />);
  const empty = !!options && options.years.length === 0 && pathname !== "/quality";

  useEffect(() => {
    // Braces matter: newer browsers return a promise from scrollTo, and React would call it as a clean-up.
    window.scrollTo(0, 0);
    setMoreOpen(false);
  }, [pathname]);

  return (
    <div className="shell">
      <a className="skip-link" href="#main">رفتن به محتوا</a>
      <aside className="side">
        <span className="brand"><Icon name="bars" size={22} /> تحلیل فروش</span>
        <nav className="sidenav" aria-label="صفحه‌ها">
          {nav.map((item) => (
            <NavLink key={item.to} to={{ pathname: item.to, search: carried }} end={item.end} className={more.includes(item) ? "not-phone" : undefined}>
              <Icon name={item.icon} />
              <span className="long">{item.label}</span>
              <span className="short">{item.short}</span>
            </NavLink>
          ))}
          {more.length > 0 && (
            <button type="button" className={`phone-more${more.some((i) => pathname.startsWith(i.to)) ? " active" : ""}`} aria-expanded={moreOpen} onClick={() => setMoreOpen(!moreOpen)}>
              <Icon name="more" /><span className="short">بیشتر</span>
            </button>
          )}
        </nav>
        {moreOpen && (
          <nav className="more-pages" aria-label="صفحه‌های دیگر">
            {more.map((item) => <NavLink key={item.to} to={{ pathname: item.to, search: carried }}><Icon name={item.icon} /> {item.label}</NavLink>)}
          </nav>
        )}
      </aside>
      <header className="topbar">
        <span className="brand"><Icon name="bars" size={22} /> تحلیل فروش</span>
        {fresh && !empty && (can("quality") ? (
          <Link className="freshness" to="/quality" title={updated}>داده تا <b>{faDate(fresh.latest_data_date)}</b></Link>
        ) : (
          <span className="freshness" title={updated}>داده تا <b>{faDate(fresh.latest_data_date)}</b></span>
        ))}
        <span className="spacer" />
        <SyncButton />
        {me && <span className="who" title={me.scope ? `داده‌های ${me.scope.join("، ") || "هیچ بخشی"}` : undefined}>{me.name}</span>}
        <button type="button" className="icon-btn" onClick={cycleTheme} title={THEME[theme].label} aria-label={`${THEME[theme].label}. تغییر پوسته`}>
          <Icon name={THEME[theme].icon} />
        </button>
        {me?.can_admin && <a className="icon-btn" href="/admin/" title="پنل مدیریت"><Icon name="settings" /> <span className="wide-only">پنل مدیریت</span></a>}
        {me && (
          <form method="post" action="/accounts/logout/">
            <input type="hidden" name="csrfmiddlewaretoken" value={csrfToken()} />
            <button type="submit" className="icon-btn" title="خروج"><Icon name="logout" /> <span className="wide-only">خروج</span></button>
          </form>
        )}
      </header>
      <main className="main" id="main" tabIndex={-1}>
        {error && <ErrorBox message={error} />}
        {!me ? !error && <Loading height={420} /> : empty ? <Welcome canAdmin={me.can_admin} /> : (
          <Routes>
            <Route path="/" element={guard("overview", <Overview />)} />
            <Route path="/targets" element={guard("targets", <Targets />)} />
            <Route path="/why" element={guard("why", <Drivers />)} />
            <Route path="/customers" element={guard("customers", <Customers />)} />
            <Route path="/customers/:code" element={guard("customers", <CustomerFile />)} />
            <Route path="/rfm" element={guard("rfm", <Rfm />)} />
            <Route path="/receivables" element={guard("receivables", <Receivables />)} />
            <Route path="/inventory" element={guard("inventory", <Inventory />)} />
            <Route path="/trend" element={guard("trend", <Trend />)} />
            <Route path="/explore" element={guard("explore", <Explore />)} />
            <Route path="/quality" element={guard("quality", <Quality />)} />
            <Route path="*" element={<div className="card welcome"><h1>این صفحه پیدا نشد</h1><Link className="btn primary" to="/">رفتن به خلاصه</Link></div>} />
          </Routes>
        )}
      </main>
    </div>
  );
}
