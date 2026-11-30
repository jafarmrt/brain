import { useEffect, useState } from "react";
import { NavLink, Route, Routes, useSearchParams } from "react-router-dom";

import { useApp } from "./context";
import { faDigits } from "./format";
import { FILTER_KEYS } from "./hooks";
import { Explore } from "./pages/Explore";
import { Overview } from "./pages/Overview";
import { Quality } from "./pages/Quality";
import { Targets } from "./pages/Targets";
import { Trend } from "./pages/Trend";

const NAV = [
  { to: "/", label: "خلاصه", end: true },
  { to: "/targets", label: "هدف و عملکرد" },
  { to: "/trend", label: "روند ماهانه" },
  { to: "/explore", label: "تحلیل جزئیات" },
  { to: "/quality", label: "کیفیت داده" },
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

function csrfToken(): string {
  return document.cookie.split("; ").find((c) => c.startsWith("csrftoken="))?.split("=")[1] ?? "";
}

export function App() {
  const { me, options } = useApp();
  const [theme, cycleTheme] = useTheme();
  const [search] = useSearchParams();
  // Keep the global filters when moving between pages.
  const carried = new URLSearchParams([...search.entries()].filter(([k]) => (FILTER_KEYS as readonly string[]).includes(k))).toString();
  const fresh = options?.freshness;

  return (
    <div className="shell">
      <header className="topbar">
        <span className="brand">تحلیل فروش</span>
        {fresh && (
          <span className="freshness">
            داده تا {faDigits(fresh.latest_data_date)}
            {fresh.last_import && ` · آخرین به‌روزرسانی ${new Date(fresh.last_import).toLocaleString("fa-IR", { dateStyle: "short", timeStyle: "short" })}`}
          </span>
        )}
        <span className="spacer" />
        <button type="button" className="icon-btn" onClick={cycleTheme} title="تغییر پوسته">
          {theme === "auto" ? "پوسته: خودکار" : theme === "light" ? "پوسته: روشن" : "پوسته: تیره"}
        </button>
        {me?.can_admin && <a className="icon-btn" href="/admin/">پنل مدیریت</a>}
        {me && (
          <form method="post" action="/accounts/logout/">
            <input type="hidden" name="csrfmiddlewaretoken" value={csrfToken()} />
            <button type="submit" className="icon-btn" title={me.name}>خروج</button>
          </form>
        )}
      </header>
      <nav className="sidenav" aria-label="صفحه‌ها">
        {NAV.map((item) => (
          <NavLink key={item.to} to={{ pathname: item.to, search: carried }} end={item.end}>
            {item.label}
          </NavLink>
        ))}
      </nav>
      <main className="main">
        <Routes>
          <Route path="/" element={<Overview />} />
          <Route path="/targets" element={<Targets />} />
          <Route path="/trend" element={<Trend />} />
          <Route path="/explore" element={<Explore />} />
          <Route path="/quality" element={<Quality />} />
          <Route path="*" element={<div className="notice">این صفحه پیدا نشد.</div>} />
        </Routes>
      </main>
    </div>
  );
}
