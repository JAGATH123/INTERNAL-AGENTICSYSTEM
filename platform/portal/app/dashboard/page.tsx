"use client";
import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { getAuth, getToken, getRole, getName, getUsername, getCompanySlug, logout, apiFetch, setAuth } from "../lib/auth";

type Company = {
  id: string;
  name: string;
  slug: string;
  parent_id: string | null;
  children: Company[];
};

type App = {
  slug: string;
  name: string;
  description: string;
  path: string;
  status: "live" | "soon";
  icon: React.ReactNode;
  externalAuth?: boolean;
};

const ALL_APPS: App[] = [
  {
    slug: "feedback",
    name: "Feedback System",
    description: "Student emotion capture & workshop analytics",
    path: process.env.NEXT_PUBLIC_FEEDBACK_URL ?? "/feedback",
    status: "live",
    icon: (
      <svg className="w-8 h-8" fill="none" stroke="currentColor" strokeWidth={1.5} viewBox="0 0 24 24">
        <path strokeLinecap="round" strokeLinejoin="round" d="M15.182 15.182a4.5 4.5 0 01-6.364 0M21 12a9 9 0 11-18 0 9 9 0 0118 0zM9.75 9.75c0 .414-.168.75-.375.75S9 10.164 9 9.75 9.168 9 9.375 9s.375.336.375.75zm4.875 0c0 .414-.168.75-.375.75s-.375-.336-.375-.75.168-.75.375-.75.375.336.375.75z" />
      </svg>
    ),
  },
  {
    slug: "qc",
    name: "QC Agent",
    description: "Quality control inspection & defect tracking",
    path: process.env.NEXT_PUBLIC_QC_URL ?? "/qc",
    status: "soon",
    icon: (
      <svg className="w-8 h-8" fill="none" stroke="currentColor" strokeWidth={1.5} viewBox="0 0 24 24">
        <path strokeLinecap="round" strokeLinejoin="round" d="M9 12.75L11.25 15 15 9.75M21 12a9 9 0 11-18 0 9 9 0 0118 0z" />
      </svg>
    ),
  },
  {
    slug: "timesheet",
    name: "Timesheet",
    description: "Attendance & time tracking for staff",
    path: process.env.NEXT_PUBLIC_TIMESHEET_URL ?? "/timesheet",
    status: "live",
    icon: (
      <svg className="w-8 h-8" fill="none" stroke="currentColor" strokeWidth={1.5} viewBox="0 0 24 24">
        <path strokeLinecap="round" strokeLinejoin="round" d="M12 6v6h4.5m4.5 0a9 9 0 11-18 0 9 9 0 0118 0z" />
      </svg>
    ),
  },
  {
    slug: "hr",
    name: "HR Management",
    description: "Employee records & HR workflows",
    // Portal appends ?lof_token=... and lands on the Django SSO view
    path: (process.env.NEXT_PUBLIC_HR_URL ?? "http://localhost:8001") + "/sso/",
    status: "live",
    icon: (
      <svg className="w-8 h-8" fill="none" stroke="currentColor" strokeWidth={1.5} viewBox="0 0 24 24">
        <path strokeLinecap="round" strokeLinejoin="round" d="M15 19.128a9.38 9.38 0 002.625.372 9.337 9.337 0 004.121-.952 4.125 4.125 0 00-7.533-2.493M15 19.128v-.003c0-1.113-.285-2.16-.786-3.07M15 19.128v.106A12.318 12.318 0 018.624 21c-2.331 0-4.512-.645-6.374-1.766l-.001-.109a6.375 6.375 0 0111.964-3.07M12 6.375a3.375 3.375 0 11-6.75 0 3.375 3.375 0 016.75 0zm8.25 2.25a2.625 2.625 0 11-5.25 0 2.625 2.625 0 015.25 0z" />
      </svg>
    ),
  },
  {
    slug: "syncflow",
    name: "SyncFlow CRM",
    description: "CRM monitoring & sales pipeline insights",
    // Portal appends ?lof_token=... and lands on the SyncFlow SSO callback
    path: (process.env.NEXT_PUBLIC_SYNCFLOW_URL ?? "/syncflow") + "/sso",
    status: "live",
    icon: (
      <svg className="w-8 h-8" fill="none" stroke="currentColor" strokeWidth={1.5} viewBox="0 0 24 24">
        <path strokeLinecap="round" strokeLinejoin="round" d="M16.023 9.348h4.992v-.001M2.985 19.644v-4.992m0 0h4.992m-4.993 0l3.181 3.183a8.25 8.25 0 0013.803-3.7M4.031 9.865a8.25 8.25 0 0113.803-3.7l3.181 3.182m0-4.991v4.99" />
      </svg>
    ),
  },
];

export default function Dashboard() {
  const router = useRouter();
  const [allowedApps, setAllowedApps] = useState<string[]>([]);
  const [loading, setLoading] = useState(true);
  const [auth, setAuthState] = useState<{ role: string | null; name: string | null; username: string | null }>({ role: null, name: null, username: null });
  const [companies, setCompanies] = useState<Company[]>([]);
  const [activeSlug, setActiveSlug] = useState<string | null>(null);
  const [companyOpen, setCompanyOpen] = useState(false);

  useEffect(() => {
    setAuthState({ role: getRole(), name: getName(), username: getUsername() });
    setActiveSlug(getCompanySlug());
  }, []);

  useEffect(() => {
    if (!getToken()) { router.replace("/login"); return; }
    apiFetch("/auth/me/apps")
      .then(r => r.json())
      .then(d => setAllowedApps(d.apps ?? []))
      .catch(() => setAllowedApps([]))
      .finally(() => setLoading(false));
    // Load companies for the switcher (flat list)
    apiFetch("/companies?flat=true")
      .then(r => r.json())
      .then((d: Company[]) => setCompanies(Array.isArray(d) ? d : []))
      .catch(() => {});
  }, [router]);

  const { name, role } = auth;

  function handleLogout() {
    logout();
    router.replace("/login");
  }

  async function switchCompany(companyId: string | null) {
    try {
      const res = await apiFetch("/companies/switch", {
        method: "POST",
        body: JSON.stringify({ company_id: companyId }),
      });
      const data = await res.json();
      if (data.access_token) {
        const current = getAuth()!;
        setAuth({
          ...current,
          token:        data.access_token,
          company_id:   data.company_id   ?? null,
          company_slug: data.company_slug ?? null,
        });
        setActiveSlug(data.company_slug ?? null);
      }
    } catch {}
    setCompanyOpen(false);
  }

  const visibleApps = ALL_APPS.filter(a => allowedApps.includes(a.slug));
  const lockedApps  = ALL_APPS.filter(a => !allowedApps.includes(a.slug));

  return (
    <div className="min-h-screen" style={{ background: "var(--bg-primary)" }}>
      {/* Header */}
      <header className="bg-white border-b-2 border-gray-200 px-8 py-4 flex items-center justify-between">
        <div>
          <p
            className="text-xs uppercase tracking-[0.3em]"
            style={{ fontFamily: "var(--font-heading)", color: "var(--text-muted)" }}
          >
            LOF Internal
          </p>
          <h1
            className="text-xl font-bold uppercase tracking-widest"
            style={{ fontFamily: "var(--font-heading)", color: "var(--brand)" }}
          >
            Platform
          </h1>
        </div>
        <div className="flex items-center gap-3">

          {/* ── Company Switcher (Horilla-style) ── */}
          {companies.length > 0 && (
            <div style={{ position: "relative" }}>
              <button
                onClick={() => setCompanyOpen(o => !o)}
                style={{
                  fontFamily: "var(--font-heading)",
                  fontSize: "0.65rem",
                  fontWeight: 700,
                  letterSpacing: "0.12em",
                  textTransform: "uppercase",
                  padding: "0.5rem 1rem",
                  border: "2px solid var(--brand-border)",
                  borderRadius: "var(--radius-md, 6px)",
                  background: activeSlug ? "var(--brand-bg)" : "transparent",
                  color: "var(--brand)",
                  cursor: "pointer",
                  display: "flex",
                  alignItems: "center",
                  gap: 6,
                }}
              >
                {/* building icon */}
                <svg width="13" height="13" fill="none" stroke="currentColor" strokeWidth={2} viewBox="0 0 24 24">
                  <path strokeLinecap="round" strokeLinejoin="round" d="M3 21h18M3 7l9-4 9 4M4 7v14M20 7v14M9 21V11m6 10V11M9 11h6" />
                </svg>
                {activeSlug ? activeSlug.toUpperCase() : "All Companies"}
                <svg width="10" height="10" fill="none" stroke="currentColor" strokeWidth={2.5} viewBox="0 0 24 24">
                  <path strokeLinecap="round" strokeLinejoin="round" d="M19 9l-7 7-7-7" />
                </svg>
              </button>

              {companyOpen && (
                <div
                  style={{
                    position: "absolute",
                    top: "calc(100% + 6px)",
                    right: 0,
                    minWidth: 180,
                    background: "var(--bg-white)",
                    border: "2px solid var(--border)",
                    borderRadius: "var(--radius-md, 6px)",
                    boxShadow: "0 8px 24px rgba(0,0,0,0.12)",
                    zIndex: 100,
                    overflow: "hidden",
                  }}
                >
                  {/* "All Companies" option — super_admin only */}
                  {role === "super_admin" && (
                    <button
                      onClick={() => switchCompany(null)}
                      style={{
                        width: "100%",
                        textAlign: "left",
                        padding: "10px 14px",
                        fontFamily: "var(--font-heading)",
                        fontSize: "0.65rem",
                        fontWeight: 700,
                        letterSpacing: "0.12em",
                        textTransform: "uppercase",
                        color: !activeSlug ? "var(--brand)" : "var(--text-secondary)",
                        background: !activeSlug ? "var(--brand-bg)" : "transparent",
                        border: "none",
                        borderBottom: "1px solid var(--border)",
                        cursor: "pointer",
                        display: "flex",
                        alignItems: "center",
                        gap: 8,
                      }}
                    >
                      {!activeSlug && <span style={{ color: "#059669" }}>✓</span>}
                      All Companies
                    </button>
                  )}
                  {/* Company list */}
                  {companies.map(c => (
                    <button
                      key={c.id}
                      onClick={() => switchCompany(c.id)}
                      style={{
                        width: "100%",
                        textAlign: "left",
                        padding: "10px 14px",
                        fontFamily: "var(--font-heading)",
                        fontSize: "0.65rem",
                        fontWeight: 700,
                        letterSpacing: "0.12em",
                        textTransform: "uppercase",
                        color: activeSlug === c.slug ? "var(--brand)" : "var(--text-secondary)",
                        background: activeSlug === c.slug ? "var(--brand-bg)" : "transparent",
                        border: "none",
                        borderBottom: "1px solid var(--border)",
                        cursor: "pointer",
                        display: "flex",
                        alignItems: "center",
                        gap: 8,
                      }}
                    >
                      {activeSlug === c.slug && <span style={{ color: "#059669" }}>✓</span>}
                      {c.parent_id && <span style={{ color: "var(--text-muted)", fontSize: "0.6rem" }}>└</span>}
                      {c.name}
                    </button>
                  ))}
                </div>
              )}
            </div>
          )}

          <div className="text-right hidden sm:block">
            <p
              className="text-sm font-semibold"
              style={{ fontFamily: "var(--font-body)", color: "var(--text-primary)" }}
            >
              {name || "User"}
            </p>
            <p
              className="text-xs uppercase tracking-wider"
              style={{ fontFamily: "var(--font-heading)", color: "var(--text-muted)", fontSize: "0.65rem" }}
            >
              {role}
            </p>
          </div>
          <a
            href="/agent-dashboard"
            className="btn"
            style={{
              fontFamily: "var(--font-heading)",
              fontSize: "0.65rem",
              padding: "0.5rem 1rem",
              background: "var(--brand-bg)",
              border: "2px solid var(--brand-border)",
              color: "var(--brand)",
            }}
          >
            Agent Dashboard
          </a>
          {(role === "admin" || role === "super_admin") && (
            <>
              <a
                href="/employee-management"
                className="btn"
                style={{
                  fontFamily: "var(--font-heading)",
                  fontSize: "0.65rem",
                  padding: "0.5rem 1rem",
                  background: "var(--brand-bg)",
                  border: "2px solid var(--brand-border)",
                  color: "var(--brand)",
                }}
              >
                Employees
              </a>
              <a
                href="/admin/users"
                className="btn"
                style={{
                  fontFamily: "var(--font-heading)",
                  fontSize: "0.65rem",
                  padding: "0.5rem 1rem",
                  background: "var(--brand-bg)",
                  border: "2px solid var(--brand-border)",
                  color: "var(--brand)",
                }}
              >
                Manage Users
              </a>
              {role === "super_admin" && (
                <a
                  href="/admin/hierarchy"
                  className="btn"
                  style={{
                    fontFamily: "var(--font-heading)",
                    fontSize: "0.65rem",
                    padding: "0.5rem 1rem",
                    background: "#fef3c7",
                    border: "2px solid #fcd34d",
                    color: "#92400e",
                    fontWeight: 700,
                  }}
                >
                  ★ Admin Hierarchy
                </a>
              )}
            </>
          )}
          <button
            onClick={handleLogout}
            className="btn"
            style={{
              fontFamily: "var(--font-heading)",
              fontSize: "0.65rem",
              padding: "0.5rem 1rem",
              border: "2px solid var(--border)",
              color: "var(--text-secondary)",
            }}
          >
            Sign Out
          </button>
        </div>
      </header>

      <main className="max-w-6xl mx-auto px-6 py-10 space-y-10">
        {/* Welcome */}
        <div>
          <h2
            className="text-2xl font-bold uppercase tracking-widest"
            style={{ fontFamily: "var(--font-heading)", color: "var(--text-primary)" }}
          >
            Your Apps
          </h2>
          <p style={{ fontFamily: "var(--font-body)", color: "var(--text-secondary)" }}>
            Select an application to get started
          </p>
        </div>

        {loading ? (
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-6">
            {[1,2,3].map(i => (
              <div key={i} className="card p-6 animate-pulse h-40" />
            ))}
          </div>
        ) : (
          <>
            {/* Accessible apps */}
            {visibleApps.length > 0 && (
              <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-6">
                {visibleApps.map(app => (
                  <AppTile key={app.slug} app={app} locked={false} />
                ))}
              </div>
            )}

            {/* Locked apps (admin sees all, others see locked ones) */}
            {lockedApps.length > 0 && (
              <div>
                <p
                  className="text-xs uppercase tracking-[0.2em] mb-4"
                  style={{ fontFamily: "var(--font-heading)", color: "var(--text-muted)" }}
                >
                  Not Assigned
                </p>
                <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-6">
                  {lockedApps.map(app => (
                    <AppTile key={app.slug} app={app} locked={true} />
                  ))}
                </div>
              </div>
            )}

            {visibleApps.length === 0 && lockedApps.length === ALL_APPS.length && (
              <div className="card p-10 text-center">
                <p style={{ fontFamily: "var(--font-body)", color: "var(--text-muted)" }}>
                  No apps assigned yet. Contact your administrator.
                </p>
              </div>
            )}
          </>
        )}
      </main>
    </div>
  );
}

function AppTile({ app, locked }: { app: App; locked: boolean }) {
  const statusColors = {
    live: { bg: "#ecfdf5", border: "#a7f3d0", text: "#059669" },
    soon: { bg: "#f3f4f6", border: "#e5e7eb", text: "#9ca3af" },
  };
  const s = statusColors[app.status];

  return (
    <div
      className={`card p-6 flex flex-col gap-4 transition-all duration-200 ${
        locked ? "opacity-40 cursor-not-allowed" : app.status === "live" ? "cursor-pointer" : "cursor-default opacity-70"
      }`}
      onClick={() => {
        if (!locked && app.status === "live") {
          if (app.externalAuth) {
            window.location.href = app.path;
            return;
          }
          const a = getAuth();
          if (!a) { window.location.href = app.path; return; }
          const url = new URL(app.path, window.location.origin);
          url.searchParams.set("lof_token",    a.token);
          url.searchParams.set("lof_role",     a.role);
          url.searchParams.set("lof_username", a.username);
          if (a.full_name) url.searchParams.set("lof_name", a.full_name);
          window.location.href = url.toString();
        }
      }}
    >
      <div className="flex items-start justify-between">
        <div
          className="p-3 rounded-xl"
          style={{ background: locked ? "#f3f4f6" : "var(--brand-bg)", color: locked ? "#9ca3af" : "var(--brand)" }}
        >
          {app.icon}
        </div>
        <span
          className="text-xs font-bold uppercase tracking-widest px-3 py-1 rounded-full border"
          style={{
            fontFamily: "var(--font-heading)",
            fontSize: "0.6rem",
            background: s.bg,
            borderColor: s.border,
            color: s.text,
          }}
        >
          {app.status === "live" ? "Live" : "Coming Soon"}
        </span>
      </div>

      <div>
        <h3
          className="font-bold uppercase tracking-wider text-base"
          style={{ fontFamily: "var(--font-heading)", color: "var(--text-primary)" }}
        >
          {app.name}
        </h3>
        <p
          className="text-sm mt-1"
          style={{ fontFamily: "var(--font-body)", color: "var(--text-secondary)" }}
        >
          {app.description}
        </p>
      </div>

      {!locked && app.status === "live" && (
        <div
          className="flex items-center gap-1 text-xs font-semibold uppercase tracking-wider mt-auto"
          style={{ fontFamily: "var(--font-heading)", color: "var(--brand)", fontSize: "0.65rem" }}
        >
          Open
          <svg className="w-3.5 h-3.5" fill="none" stroke="currentColor" strokeWidth={2.5} viewBox="0 0 24 24">
            <path strokeLinecap="round" strokeLinejoin="round" d="M13.5 4.5L21 12m0 0l-7.5 7.5M21 12H3" />
          </svg>
        </div>
      )}
    </div>
  );
}
