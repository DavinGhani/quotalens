import { useEffect, useState } from "react";
import { NavLink, Outlet, useLocation, useNavigate } from "react-router-dom";
import {
  BarChart3,
  Crosshair,
  FileSpreadsheet,
  History,
  Menu,
  PanelLeftClose,
  PanelLeftOpen,
  SlidersHorizontal,
  Upload,
  X,
} from "lucide-react";

import { fetchHealth } from "../lib/api";
import type { HealthResponse } from "../types/api";

const NAV_ITEMS = [
  { to: "/", label: "Executive Overview", icon: BarChart3, end: true },
  { to: "/deals", label: "Deal Inspector", icon: SlidersHorizontal, end: false },
  { to: "/batch", label: "Batch CSV Scoring", icon: FileSpreadsheet, end: true },
  { to: "/logs", label: "Sync Audit Logs", icon: History, end: true },
] as const;

function resolvePageTitle(pathname: string): string {
  if (pathname === "/") {
    return "Executive Overview";
  }
  if (pathname.startsWith("/deals")) {
    const parts = pathname.split("/").filter(Boolean);
    const dealId = parts[1];
    return dealId ? `Deal Inspector: ${dealId}` : "Deal Inspector";
  }
  if (pathname.startsWith("/batch")) {
    return "Batch CSV Scoring";
  }
  if (pathname.startsWith("/logs")) {
    return "Sync Audit Logs";
  }
  return "QuotaLens";
}

export function Layout() {
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [sidebarExpanded, setSidebarExpanded] = useState(true);
  const [mobileDrawerOpen, setMobileDrawerOpen] = useState(false);
  const location = useLocation();
  const navigate = useNavigate();

  useEffect(() => {
    let active = true;
    fetchHealth()
      .then((res) => {
        if (active) {
          setHealth(res);
        }
      })
      .catch(() => {
        // Keep safe Dry-Run pill when health endpoint is unreachable
      });
    return () => {
      active = false;
    };
  }, []);

  useEffect(() => {
    setMobileDrawerOpen(false);
  }, [location.pathname]);

  useEffect(() => {
    if (!mobileDrawerOpen) {
      return;
    }
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        setMobileDrawerOpen(false);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [mobileDrawerOpen]);

  const pageTitle = resolvePageTitle(location.pathname);
  const isLiveMode = health?.integration_mode === "LIVE";

  return (
    <div className="min-h-screen bg-[#F8FAFC] text-[#0F172A]">
      {/* Desktop Collapsible Sidebar: 232px Expanded <-> 64px Icon Rail */}
      <aside
        aria-label="Sidebar navigation"
        className={[
          "fixed inset-y-0 left-0 z-30 hidden flex-col border-r border-slate-200/90 bg-white transition-[width] duration-200 ease-out lg:flex",
          sidebarExpanded ? "w-[232px]" : "w-[64px]",
        ].join(" ")}
      >
        {/* Brand Row */}
        <div
          className={[
            "flex h-14 items-center border-b border-slate-200/80",
            sidebarExpanded ? "justify-between px-4" : "justify-center px-2",
          ].join(" ")}
        >
          <button
            type="button"
            onClick={() => navigate("/")}
            className="flex items-center gap-2.5 rounded-lg focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#2563EB]/30"
            title="QuotaLens"
          >
            <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-[#0F172A] text-white">
              <Crosshair className="h-4 w-4 text-white" strokeWidth={2.3} />
            </div>
            {sidebarExpanded && (
              <span className="text-[15px] font-semibold tracking-[-0.02em] text-[#0F172A]">
                QuotaLens
              </span>
            )}
          </button>

          {sidebarExpanded && (
            <button
              type="button"
              onClick={() => setSidebarExpanded(false)}
              className="rounded-lg p-1.5 text-[#94A3B8] transition-colors hover:bg-slate-100 hover:text-[#0F172A] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#2563EB]/30"
              aria-label="Collapse sidebar"
              title="Collapse sidebar"
            >
              <PanelLeftClose className="h-4 w-4" />
            </button>
          )}
        </div>

        {/* Navigation Links */}
        <nav className="flex-1 space-y-1 p-2.5" aria-label="Primary navigation">
          {NAV_ITEMS.map((item) => {
            const Icon = item.icon;
            return (
              <div key={item.to} className="group relative">
                <NavLink
                  to={item.to}
                  end={item.end}
                  aria-label={item.label}
                  className={({ isActive }) =>
                    [
                      "relative flex items-center rounded-lg text-[13px] font-medium transition-colors",
                      "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#2563EB]/30",
                      sidebarExpanded
                        ? "gap-3 px-3 py-2.5"
                        : "mx-auto h-10 w-10 justify-center p-0",
                      isActive
                        ? "bg-slate-100/90 text-[#0F172A] font-semibold"
                        : "text-[#475569] hover:bg-slate-50 hover:text-[#0F172A]",
                    ].join(" ")
                  }
                >
                  {({ isActive }) => (
                    <>
                      {isActive && (
                        <span
                          className="absolute left-0 top-2 bottom-2 w-[3px] rounded-r-full bg-[#2563EB]"
                          aria-hidden="true"
                        />
                      )}
                      <Icon
                        className={`h-[17px] w-[17px] shrink-0 ${
                          isActive ? "text-[#2563EB]" : "text-[#64748B]"
                        }`}
                      />
                      {sidebarExpanded && <span className="truncate">{item.label}</span>}
                    </>
                  )}
                </NavLink>

                {!sidebarExpanded && (
                  <div
                    role="tooltip"
                    className="pointer-events-none invisible absolute left-full top-1/2 z-50 ml-3 -translate-y-1/2 whitespace-nowrap rounded-lg bg-[#0F172A] px-2.5 py-1.5 text-xs font-medium text-white opacity-0 shadow-lg transition-opacity group-hover:visible group-hover:opacity-100 group-focus-within:visible group-focus-within:opacity-100"
                  >
                    {item.label}
                  </div>
                )}
              </div>
            );
          })}
        </nav>

        {/* Bottom Expand Button in Collapsed Rail */}
        {!sidebarExpanded && (
          <div className="border-t border-slate-200/80 p-2.5">
            <button
              type="button"
              onClick={() => setSidebarExpanded(true)}
              className="mx-auto flex h-10 w-10 items-center justify-center rounded-lg text-[#64748B] transition-colors hover:bg-slate-100 hover:text-[#0F172A] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#2563EB]/30"
              aria-label="Expand sidebar"
              title="Expand sidebar"
            >
              <PanelLeftOpen className="h-[17px] w-[17px]" />
            </button>
          </div>
        )}
      </aside>

      {/* Mobile Drawer */}
      {mobileDrawerOpen && (
        <div className="fixed inset-0 z-50 lg:hidden" role="dialog" aria-modal="true">
          <div
            className="fixed inset-0 bg-slate-900/30 backdrop-blur-[1px]"
            onClick={() => setMobileDrawerOpen(false)}
          />
          <div className="fixed inset-y-0 left-0 z-50 flex w-[256px] flex-col border-r border-slate-200 bg-white shadow-xl">
            <div className="flex h-14 items-center justify-between border-b border-slate-200/80 px-4">
              <div className="flex items-center gap-2.5">
                <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-[#0F172A] text-white">
                  <Crosshair className="h-4 w-4" strokeWidth={2.3} />
                </div>
                <span className="text-[15px] font-semibold tracking-[-0.02em] text-[#0F172A]">
                  QuotaLens
                </span>
              </div>
              <button
                type="button"
                onClick={() => setMobileDrawerOpen(false)}
                className="rounded-lg p-1.5 text-[#64748B] hover:bg-slate-100 hover:text-[#0F172A]"
                aria-label="Close navigation menu"
              >
                <X className="h-4 w-4" />
              </button>
            </div>
            <nav className="flex-1 space-y-1 p-3" aria-label="Mobile navigation">
              {NAV_ITEMS.map((item) => {
                const Icon = item.icon;
                return (
                  <NavLink
                    key={item.to}
                    to={item.to}
                    end={item.end}
                    className={({ isActive }) =>
                      [
                        "flex items-center gap-3 rounded-lg px-3 py-2.5 text-sm font-medium transition-colors",
                        isActive
                          ? "bg-slate-100 text-[#0F172A] font-semibold"
                          : "text-[#475569] hover:bg-slate-50 hover:text-[#0F172A]",
                      ].join(" ")
                    }
                  >
                    {({ isActive }) => (
                      <>
                        <Icon
                          className={`h-4 w-4 shrink-0 ${
                            isActive ? "text-[#2563EB]" : "text-[#64748B]"
                          }`}
                        />
                        <span>{item.label}</span>
                      </>
                    )}
                  </NavLink>
                );
              })}
            </nav>
          </div>
        </div>
      )}

      {/* Main Fluid Content Frame */}
      <div
        className={[
          "flex min-h-screen flex-col transition-[padding] duration-200 ease-out",
          sidebarExpanded ? "lg:pl-[232px]" : "lg:pl-[64px]",
        ].join(" ")}
      >
        <header className="sticky top-0 z-20 flex h-14 items-center justify-between gap-4 border-b border-slate-200/80 bg-[#F8FAFC]/90 px-4 backdrop-blur-md sm:px-6">
          <div className="flex min-w-0 items-center gap-3">
            <button
              type="button"
              onClick={() => setMobileDrawerOpen(true)}
              className="inline-flex h-8 w-8 items-center justify-center rounded-lg border border-slate-200 bg-white text-[#475569] hover:text-[#0F172A] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#2563EB]/30 lg:hidden"
              aria-label="Open menu"
            >
              <Menu className="h-4 w-4" />
            </button>

            <h1 className="truncate text-[16px] font-semibold tracking-[-0.02em] text-[#0F172A]">
              {pageTitle}
            </h1>
          </div>

          <div className="flex shrink-0 items-center gap-2.5">
            <div className="group relative">
              <button
                type="button"
                className={[
                  "inline-flex h-8 items-center gap-1.5 rounded-full px-3 text-xs font-medium ring-1 ring-inset transition-colors",
                  "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#2563EB]/30",
                  isLiveMode
                    ? "bg-[#ECFDF5] text-[#059669] ring-emerald-200/80"
                    : "bg-[#FFFBEB] text-[#D97706] ring-amber-200/80",
                ].join(" ")}
                aria-describedby="integration-mode-tooltip"
              >
                <span
                  className={`h-1.5 w-1.5 rounded-full ${
                    isLiveMode ? "bg-[#059669]" : "bg-[#D97706]"
                  }`}
                  aria-hidden="true"
                />
                <span>{isLiveMode ? "Live Sandbox" : "Dry-Run Mode"}</span>
              </button>

              <div
                id="integration-mode-tooltip"
                role="tooltip"
                className="pointer-events-none invisible absolute right-0 top-full z-40 mt-2 w-72 rounded-xl bg-[#0F172A] p-3 text-xs leading-relaxed text-slate-100 opacity-0 shadow-xl transition-opacity group-focus-within:visible group-focus-within:opacity-100 group-hover:visible group-hover:opacity-100"
              >
                {isLiveMode
                  ? "Live Sandbox active: HubSpot and Discord actions dispatch to live APIs with idempotency keys and rate limits."
                  : "Dry-Run active: HubSpot and Discord payloads are built and stored in Sync Audit Logs without external API calls."}
              </div>
            </div>

            <button
              type="button"
              onClick={() => navigate("/batch")}
              className="hidden h-8 items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-3 text-xs font-medium text-[#0F172A] transition-colors hover:bg-slate-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#2563EB]/30 sm:inline-flex"
            >
              <Upload className="h-3.5 w-3.5 text-[#475569]" />
              <span>Upload CSV</span>
            </button>
          </div>
        </header>

        <main className="mx-auto w-full max-w-[1520px] flex-1 px-4 py-6 sm:px-6 lg:px-8">
          <Outlet context={{ health }} />
        </main>
      </div>
    </div>
  );
}
