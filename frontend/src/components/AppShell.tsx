import {
  Activity,
  Database,
  FlaskConical,
  GitCompare,
  LayoutDashboard,
  Menu,
  X,
} from "lucide-react";
import { useEffect, useState } from "react";
import { NavLink, Outlet, useLocation } from "react-router-dom";
import { API_BASE_URL } from "../api/client";

const NAV_ITEMS = [
  { to: "/", label: "Dashboard", icon: LayoutDashboard, end: true },
  { to: "/live", label: "Live Monitoring", icon: Activity },
  { to: "/experiments", label: "Experiments", icon: FlaskConical },
  { to: "/compare", label: "Compare", icon: GitCompare },
  { to: "/rndb", label: "RNDB Explorer", icon: Database },
];

const PAGE_TITLES: Array<{ prefix: string; title: string }> = [
  { prefix: "/live", title: "Live Monitoring" },
  { prefix: "/experiments", title: "Experiments" },
  { prefix: "/compare", title: "Compare Experiments" },
  { prefix: "/rndb", title: "RNDB Explorer" },
];

function titleForPath(pathname: string): string {
  if (pathname === "/") {
    return "Dashboard";
  }
  const match = PAGE_TITLES.find(({ prefix }) => pathname.startsWith(prefix));
  return match?.title ?? "DB Workload Analyzer";
}

export function AppShell() {
  const [menuOpen, setMenuOpen] = useState(false);
  const location = useLocation();

  useEffect(() => {
    setMenuOpen(false);
  }, [location.pathname]);

  return (
    <div className="app-shell">
      <aside className={`sidebar ${menuOpen ? "sidebar-open" : ""}`}>
        <div className="brand-row">
          <NavLink className="brand" to="/">
            <span className="brand-mark">
              <Database size={20} />
            </span>
            <span>
              <strong>DB Workload</strong>
              <small>Analyzer</small>
            </span>
          </NavLink>
          <button
            className="icon-button sidebar-close"
            type="button"
            onClick={() => setMenuOpen(false)}
            aria-label="Close navigation"
          >
            <X size={18} />
          </button>
        </div>

        <nav className="nav-list" aria-label="Primary navigation">
          {NAV_ITEMS.map(({ to, label, icon: Icon, end }) => (
            <NavLink
              key={to}
              to={to}
              end={end}
              className={({ isActive }) => `nav-link ${isActive ? "nav-link-active" : ""}`}
            >
              <Icon size={18} />
              <span>{label}</span>
            </NavLink>
          ))}
        </nav>

        <div className="sidebar-footer">
          <span className="phase-chip">Phase 3</span>
          <p>Experiment reports and live telemetry from the Spring Boot API.</p>
        </div>
      </aside>

      {menuOpen ? (
        <button
          className="sidebar-backdrop"
          type="button"
          aria-label="Close navigation"
          onClick={() => setMenuOpen(false)}
        />
      ) : null}

      <div className="app-main">
        <header className="topbar">
          <button
            className="icon-button menu-button"
            type="button"
            onClick={() => setMenuOpen(true)}
            aria-label="Open navigation"
          >
            <Menu size={20} />
          </button>
          <span className="topbar-title">{titleForPath(location.pathname)}</span>
          <span className="api-chip" title="Configured API base URL">
            API <code>{API_BASE_URL || "/api proxy"}</code>
          </span>
        </header>
        <main className="page-content">
          <Outlet />
        </main>
      </div>
    </div>
  );
}
