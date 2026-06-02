"use client";

import { useEffect, useState, useCallback } from "react";
import { useRouter } from "next/navigation";
import { getToken, getRole, apiFetch, logout } from "../lib/auth";

// ── Types ─────────────────────────────────────────────────────────────────────

interface Department {
  id:          number;
  name:        string;
  parent_id:   number | null;
  manager:     string | null;
  description: string | null;
}

interface Employee {
  id:                  number;
  platform_user_id:    string | null;
  horilla_employee_id: string | null;
  timewise_user_id:    string | null;
  syncflow_user_id:    string | null;
  department_id:       number | null;
  department_name:     string | null;
  full_name:           string;
  email:               string;
  badge_id:            string | null;
  designation:         string | null;
  phone:               string | null;
  is_active:           boolean;
  joined_at:           string | null;
  created_at:          string;
  in_timewise:         boolean;
  in_syncflow:         boolean;
  in_horilla:          boolean;
}

interface SyncStatus {
  summary: {
    total_platform_employees: number;
    fully_synced: number;
    orphans_in_timewise: number;
    orphans_in_syncflow: number;
    not_linked_to_timewise: number;
    not_linked_to_syncflow: number;
  };
  orphans_in_timewise:    Array<{ id: string; name: string; email: string; role: string }>;
  orphans_in_syncflow:    Array<{ id: string; name: string; email: string; role: string }>;
  not_linked_to_timewise: Array<{ id: number; full_name: string; email: string }>;
  not_linked_to_syncflow: Array<{ id: number; full_name: string; email: string }>;
}

// ── Shared style helpers ──────────────────────────────────────────────────────

const label: React.CSSProperties = {
  fontFamily:    "var(--font-heading)",
  fontSize:      10,
  fontWeight:    700,
  letterSpacing: "0.2em",
  color:         "var(--text-muted)",
  textTransform: "uppercase",
  display:       "block",
  marginBottom:  6,
};

function SyncPill({ ok, label: text }: { ok: boolean; label: string }) {
  return (
    <span style={{
      fontFamily:    "var(--font-heading)",
      fontSize:      "0.55rem",
      fontWeight:    700,
      letterSpacing: "0.12em",
      textTransform: "uppercase",
      padding:       "2px 8px",
      borderRadius:  999,
      border:        `1px solid ${ok ? "rgba(5,150,105,0.3)" : "var(--border)"}`,
      background:    ok ? "rgba(5,150,105,0.08)" : "transparent",
      color:         ok ? "#059669" : "var(--text-muted)",
    }}>
      {ok ? "✓" : "–"} {text}
    </span>
  );
}

const EMPTY_FORM = {
  full_name:           "",
  email:               "",
  designation:         "",
  department_id:       "",
  badge_id:            "",
  phone:               "",
  joined_at:           "",
  role:                "employee",
  horilla_employee_id: "",
};

// ── Page ─────────────────────────────────────────────────────────────────────

export default function EmployeeManagementPage() {
  const router = useRouter();

  const [employees,   setEmployees]   = useState<Employee[]>([]);
  const [departments, setDepartments] = useState<Department[]>([]);
  const [syncStatus,  setSyncStatus]  = useState<SyncStatus | null>(null);
  const [loading,     setLoading]     = useState(true);
  const [showCreate,  setShowCreate]  = useState(false);
  const [showDrift,   setShowDrift]   = useState(false);
  const [form,        setForm]        = useState(EMPTY_FORM);
  const [formError,   setFormError]   = useState("");
  const [saving,      setSaving]      = useState(false);
  const [filterDept,  setFilterDept]  = useState("");
  const [search,      setSearch]      = useState("");
  const [linking,     setLinking]     = useState<string | null>(null);
  const [toast,       setToast]       = useState("");

  // Auth guard — both admin and super_admin can access
  useEffect(() => {
    const role = getRole();
    if (!getToken() || (role !== "admin" && role !== "super_admin")) {
      router.replace("/login");
    }
  }, [router]);

  const showToast = (msg: string) => {
    setToast(msg);
    setTimeout(() => setToast(""), 5000);
  };

  // ── Data fetching ───────────────────────────────────────────────────────────

  const loadAll = useCallback(async () => {
    setLoading(true);
    try {
      const [empRes, deptRes] = await Promise.all([
        apiFetch("/employees?active_only=false"),
        apiFetch("/employees/departments"),
      ]);
      setEmployees(await empRes.json());
      setDepartments(await deptRes.json());
    } catch {
      // apiFetch handles 401 redirect
    } finally {
      setLoading(false);
    }
  }, []);

  const loadSyncStatus = useCallback(async () => {
    try {
      const res = await apiFetch("/employees/sync-status");
      if (res.ok) setSyncStatus(await res.json());
    } catch { /* non-fatal */ }
  }, []);

  useEffect(() => {
    loadAll();
    loadSyncStatus();
  }, [loadAll, loadSyncStatus]);

  // ── Create employee ─────────────────────────────────────────────────────────

  async function handleCreate(e: React.FormEvent) {
    e.preventDefault();
    setFormError(""); setSaving(true);
    try {
      const payload: Record<string, unknown> = { ...form };
      if (payload.department_id) payload.department_id = Number(payload.department_id);
      else delete payload.department_id;
      // Strip empty optional fields
      (["horilla_employee_id","badge_id","phone","joined_at","designation"] as const)
        .forEach(k => { if (!payload[k]) delete payload[k]; });

      const res = await apiFetch("/employees", {
        method: "POST",
        body:   JSON.stringify(payload),
      });

      if (!res.ok) {
        const d = await res.json();
        setFormError(d.detail ?? "Failed to create employee");
        return;
      }

      const created: Employee = await res.json();
      setEmployees(prev => [created, ...prev]);
      setShowCreate(false);
      setForm(EMPTY_FORM);

      const syncMsg = [
        created.platform_user_id ? "Portal" : null,
        created.in_timewise      ? "TimeWise" : null,
        created.in_syncflow      ? "SyncFlow" : null,
      ].filter(Boolean).join(", ");

      showToast(`${created.full_name} created. Provisioned in: ${syncMsg || "Portal only — will sync on first SSO login"}`);
      loadSyncStatus();
    } catch {
      setFormError("Server error — please try again");
    } finally {
      setSaving(false);
    }
  }

  // ── Deactivate / reactivate ─────────────────────────────────────────────────

  async function handleDeactivate(emp: Employee) {
    if (!confirm(`Deactivate ${emp.full_name}? They will lose portal access.`)) return;
    await apiFetch(`/employees/${emp.id}`, { method: "DELETE" });
    setEmployees(prev => prev.map(e => e.id === emp.id ? { ...e, is_active: false } : e));
    showToast(`${emp.full_name} deactivated.`);
  }

  async function handleReactivate(emp: Employee) {
    const res = await apiFetch(`/employees/${emp.id}`, {
      method: "PUT",
      body:   JSON.stringify({ is_active: true }),
    });
    const updated: Employee = await res.json();
    setEmployees(prev => prev.map(e => e.id === updated.id ? updated : e));
  }

  // ── Link orphan ─────────────────────────────────────────────────────────────

  async function linkOrphan(source: "timewise" | "syncflow", userId: string, email: string) {
    setLinking(userId);
    try {
      await apiFetch("/employees/link-orphan", {
        method: "POST",
        body:   JSON.stringify({ source, user_id: userId, email }),
      });
      showToast(`${email} linked to global employee directory.`);
      await Promise.all([loadAll(), loadSyncStatus()]);
    } finally {
      setLinking(null);
    }
  }

  // ── Filtered list ───────────────────────────────────────────────────────────

  const filtered = employees.filter(e => {
    if (filterDept && String(e.department_id) !== filterDept) return false;
    if (search) {
      const q = search.toLowerCase();
      return (
        e.full_name.toLowerCase().includes(q) ||
        e.email.toLowerCase().includes(q) ||
        (e.designation ?? "").toLowerCase().includes(q) ||
        (e.badge_id ?? "").toLowerCase().includes(q)
      );
    }
    return true;
  });

  const active   = filtered.filter(e => e.is_active);
  const inactive = filtered.filter(e => !e.is_active);
  const driftCount = (syncStatus?.summary.orphans_in_timewise ?? 0) +
                     (syncStatus?.summary.orphans_in_syncflow ?? 0);

  // ── Render ──────────────────────────────────────────────────────────────────

  return (
    <div style={{ minHeight: "100vh", background: "var(--bg-primary)" }}>

      {/* Header — same pattern as admin/users */}
      <header style={{
        background:   "var(--bg-white)",
        borderBottom: "2px solid var(--border)",
        padding:      "1rem 2rem",
        display:      "flex",
        alignItems:   "center",
        justifyContent: "space-between",
      }}>
        <div style={{ display: "flex", alignItems: "center", gap: 16 }}>
          <a
            href="/dashboard"
            style={{
              fontFamily:    "var(--font-heading)",
              fontSize:      11,
              letterSpacing: "0.15em",
              color:         "var(--text-muted)",
              textDecoration: "none",
              display:       "flex",
              alignItems:    "center",
              gap:           6,
            }}
          >
            ← Dashboard
          </a>
          <span style={{ color: "var(--border)" }}>|</span>
          <div>
            <p style={{ fontFamily: "var(--font-heading)", fontSize: 10, letterSpacing: "0.3em", color: "var(--text-muted)", textTransform: "uppercase", margin: 0 }}>
              LOF Internal
            </p>
            <h1 style={{ fontFamily: "var(--font-heading)", fontSize: 18, fontWeight: 900, letterSpacing: "0.1em", textTransform: "uppercase", color: "var(--brand)", margin: 0 }}>
              Employee Directory
            </h1>
          </div>
        </div>

        <div style={{ display: "flex", gap: 10, alignItems: "center" }}>
          {driftCount > 0 && (
            <button
              onClick={() => setShowDrift(v => !v)}
              style={{
                fontFamily:    "var(--font-heading)",
                fontSize:      "0.6rem",
                fontWeight:    700,
                letterSpacing: "0.1em",
                textTransform: "uppercase",
                padding:       "0.5rem 1rem",
                borderRadius:  8,
                border:        "1.5px solid rgba(217,119,6,0.35)",
                background:    "rgba(217,119,6,0.08)",
                color:         "#b45309",
                cursor:        "pointer",
              }}
            >
              ⚠ {driftCount} Unlinked
            </button>
          )}
          <button
            className="btn btn-primary"
            style={{ fontSize: "0.7rem", padding: "0.5rem 1.2rem" }}
            onClick={() => { setShowCreate(true); setFormError(""); setForm(EMPTY_FORM); }}
          >
            + Add Employee
          </button>
          <button
            className="btn"
            style={{ fontSize: "0.7rem", padding: "0.5rem 1rem", border: "2px solid var(--border)", color: "var(--text-secondary)" }}
            onClick={() => { logout(); router.replace("/login"); }}
          >
            Sign Out
          </button>
        </div>
      </header>

      <main style={{ maxWidth: 1200, margin: "0 auto", padding: "2rem 1.5rem" }}>

        {/* Toast */}
        {toast && (
          <div style={{
            marginBottom:  16,
            padding:       "12px 18px",
            borderRadius:  "var(--radius-md)",
            background:    "rgba(5,150,105,0.08)",
            border:        "1px solid rgba(5,150,105,0.25)",
            fontFamily:    "var(--font-body)",
            fontSize:      14,
            color:         "#059669",
          }}>
            {toast}
          </div>
        )}

        {/* Stats row */}
        <div style={{ display: "grid", gridTemplateColumns: "repeat(4,1fr)", gap: 12, marginBottom: 20 }}>
          {[
            { label: "Total",       value: employees.length },
            { label: "Active",      value: employees.filter(e => e.is_active).length },
            { label: "Fully Synced",value: employees.filter(e => e.in_timewise && e.in_syncflow).length },
            { label: "Departments", value: departments.length },
          ].map(s => (
            <div key={s.label} className="card" style={{ padding: "1rem 1.25rem" }}>
              <div style={{ fontFamily: "var(--font-heading)", fontSize: 24, fontWeight: 900, color: "var(--brand)", lineHeight: 1 }}>
                {s.value}
              </div>
              <div style={{ fontFamily: "var(--font-heading)", fontSize: 10, letterSpacing: "0.15em", textTransform: "uppercase", color: "var(--text-muted)", marginTop: 4 }}>
                {s.label}
              </div>
            </div>
          ))}
        </div>

        {/* Data drift panel */}
        {showDrift && syncStatus && driftCount > 0 && (
          <div className="card" style={{ marginBottom: 20, padding: "1.25rem 1.5rem" }}>
            <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", marginBottom: 14 }}>
              <h3 style={{ fontFamily: "var(--font-heading)", fontSize: 13, fontWeight: 800, letterSpacing: "0.1em", textTransform: "uppercase", color: "#b45309", margin: 0 }}>
                Data Drift — Unlinked Users
              </h3>
              <button
                onClick={() => setShowDrift(false)}
                style={{ background: "none", border: "none", cursor: "pointer", color: "var(--text-muted)", fontSize: 18, lineHeight: 1 }}
              >
                ×
              </button>
            </div>
            <p style={{ fontFamily: "var(--font-body)", fontSize: 13, color: "var(--text-secondary)", marginBottom: 16 }}>
              These users exist in individual apps but are not in the global directory. Click <strong>Link</strong> to promote them — agents will then be able to find them across all systems.
            </p>

            {syncStatus.orphans_in_timewise.length > 0 && (
              <div style={{ marginBottom: 14 }}>
                <p style={{ ...label, marginBottom: 8 }}>TimeWise only ({syncStatus.orphans_in_timewise.length})</p>
                {syncStatus.orphans_in_timewise.map(u => (
                  <div key={u.id} style={{ display: "flex", alignItems: "center", justifyContent: "space-between", padding: "8px 12px", borderRadius: "var(--radius-md)", background: "var(--bg-primary)", marginBottom: 4 }}>
                    <div>
                      <span style={{ fontFamily: "var(--font-heading)", fontSize: 13, fontWeight: 700, color: "var(--text-primary)" }}>{u.name}</span>
                      <span style={{ fontFamily: "var(--font-mono)", fontSize: 11, color: "var(--text-muted)", marginLeft: 10 }}>{u.email}</span>
                      <span style={{ fontFamily: "var(--font-heading)", fontSize: 10, color: "var(--text-muted)", marginLeft: 8, textTransform: "uppercase", letterSpacing: "0.1em" }}>{u.role}</span>
                    </div>
                    <button
                      className="btn"
                      disabled={linking === u.id}
                      onClick={() => linkOrphan("timewise", u.id, u.email)}
                      style={{ fontSize: "0.6rem", padding: "4px 12px", border: "1.5px solid var(--brand-border)", color: "var(--brand)" }}
                    >
                      {linking === u.id ? "Linking…" : "Link"}
                    </button>
                  </div>
                ))}
              </div>
            )}

            {syncStatus.orphans_in_syncflow.length > 0 && (
              <div>
                <p style={{ ...label, marginBottom: 8 }}>SyncFlow only ({syncStatus.orphans_in_syncflow.length})</p>
                {syncStatus.orphans_in_syncflow.map(u => (
                  <div key={u.id} style={{ display: "flex", alignItems: "center", justifyContent: "space-between", padding: "8px 12px", borderRadius: "var(--radius-md)", background: "var(--bg-primary)", marginBottom: 4 }}>
                    <div>
                      <span style={{ fontFamily: "var(--font-heading)", fontSize: 13, fontWeight: 700, color: "var(--text-primary)" }}>{u.name}</span>
                      <span style={{ fontFamily: "var(--font-mono)", fontSize: 11, color: "var(--text-muted)", marginLeft: 10 }}>{u.email}</span>
                    </div>
                    <button
                      className="btn"
                      disabled={linking === u.id}
                      onClick={() => linkOrphan("syncflow", u.id, u.email)}
                      style={{ fontSize: "0.6rem", padding: "4px 12px", border: "1.5px solid var(--brand-border)", color: "var(--brand)" }}
                    >
                      {linking === u.id ? "Linking…" : "Link"}
                    </button>
                  </div>
                ))}
              </div>
            )}
          </div>
        )}

        {/* Filters */}
        <div style={{ display: "flex", gap: 12, marginBottom: 16, flexWrap: "wrap" }}>
          <input
            className="input"
            style={{ flex: 1, minWidth: 200 }}
            placeholder="Search by name, email, badge ID, designation…"
            value={search}
            onChange={e => setSearch(e.target.value)}
          />
          <select
            className="input"
            style={{ width: 200, fontFamily: "var(--font-body)" }}
            value={filterDept}
            onChange={e => setFilterDept(e.target.value)}
          >
            <option value="">All Departments</option>
            {departments.map(d => (
              <option key={d.id} value={String(d.id)}>{d.name}</option>
            ))}
          </select>
        </div>

        {/* Employee list */}
        {loading ? (
          <div style={{ display: "flex", flexDirection: "column", gap: 10 }}>
            {[1,2,3].map(i => (
              <div key={i} className="card" style={{ height: 72, opacity: 0.5 }} />
            ))}
          </div>
        ) : active.length === 0 && inactive.length === 0 ? (
          <div className="card" style={{ padding: "3rem", textAlign: "center" }}>
            <p style={{ fontFamily: "var(--font-body)", color: "var(--text-muted)" }}>
              No employees found. Add one with the button above.
            </p>
          </div>
        ) : (
          <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>

            {/* Active */}
            {active.map(emp => (
              <div
                key={emp.id}
                className="card"
                style={{ padding: "1rem 1.5rem", display: "flex", alignItems: "center", gap: 16, flexWrap: "wrap" }}
              >
                {/* Name + role */}
                <div style={{ flex: "0 0 230px", minWidth: 0 }}>
                  <p style={{ fontFamily: "var(--font-heading)", fontWeight: 700, fontSize: 14, letterSpacing: "0.05em", color: "var(--text-primary)", margin: 0 }}>
                    {emp.full_name}
                  </p>
                  <p style={{ fontFamily: "var(--font-mono)", fontSize: 11, color: "var(--text-muted)", margin: "2px 0 0" }}>
                    {emp.email}
                  </p>
                </div>

                {/* Dept / designation */}
                <div style={{ flex: "0 0 180px" }}>
                  {emp.department_name && (
                    <span style={{
                      fontFamily:    "var(--font-heading)",
                      fontSize:      "0.6rem",
                      fontWeight:    700,
                      letterSpacing: "0.12em",
                      textTransform: "uppercase",
                      padding:       "3px 10px",
                      borderRadius:  999,
                      background:    "var(--brand-bg)",
                      color:         "var(--brand)",
                      border:        "1px solid var(--brand-border)",
                    }}>
                      {emp.department_name}
                    </span>
                  )}
                  {emp.designation && (
                    <p style={{ fontFamily: "var(--font-body)", fontSize: 12, color: "var(--text-secondary)", margin: "4px 0 0" }}>
                      {emp.designation}
                    </p>
                  )}
                </div>

                {/* Badge ID */}
                <div style={{ flex: "0 0 90px" }}>
                  {emp.badge_id && (
                    <span style={{ fontFamily: "var(--font-mono)", fontSize: 11, color: "var(--text-muted)" }}>
                      {emp.badge_id}
                    </span>
                  )}
                </div>

                {/* Sync pills */}
                <div style={{ flex: 1, display: "flex", flexWrap: "wrap", gap: 6 }}>
                  <SyncPill ok={!!emp.platform_user_id} label="Portal"    />
                  <SyncPill ok={emp.in_timewise}        label="TimeWise"  />
                  <SyncPill ok={emp.in_syncflow}        label="SyncFlow"  />
                  <SyncPill ok={emp.in_horilla}         label="Horilla"   />
                </div>

                {/* Actions */}
                <button
                  onClick={() => handleDeactivate(emp)}
                  style={{
                    fontFamily:    "var(--font-heading)",
                    fontSize:      "0.6rem",
                    letterSpacing: "0.1em",
                    textTransform: "uppercase",
                    padding:       "4px 12px",
                    borderRadius:  6,
                    border:        "1.5px solid var(--accent-border)",
                    background:    "transparent",
                    color:         "var(--accent)",
                    cursor:        "pointer",
                    flexShrink:    0,
                  }}
                >
                  Deactivate
                </button>
              </div>
            ))}

            {/* Inactive section */}
            {inactive.length > 0 && (
              <>
                <div style={{ marginTop: 16, marginBottom: 8 }}>
                  <p style={{ fontFamily: "var(--font-heading)", fontSize: 10, letterSpacing: "0.2em", color: "var(--text-muted)", textTransform: "uppercase" }}>
                    Inactive / Deactivated ({inactive.length})
                  </p>
                </div>
                {inactive.map(emp => (
                  <div
                    key={emp.id}
                    className="card"
                    style={{ padding: "0.75rem 1.5rem", display: "flex", alignItems: "center", gap: 16, opacity: 0.55, flexWrap: "wrap" }}
                  >
                    <div style={{ flex: "0 0 230px" }}>
                      <p style={{ fontFamily: "var(--font-heading)", fontWeight: 700, fontSize: 13, color: "var(--text-secondary)", margin: 0 }}>
                        {emp.full_name}
                      </p>
                      <p style={{ fontFamily: "var(--font-mono)", fontSize: 11, color: "var(--text-muted)", margin: "2px 0 0" }}>
                        {emp.email}
                      </p>
                    </div>
                    <div style={{ flex: "0 0 180px" }}>
                      <span style={{ fontFamily: "var(--font-body)", fontSize: 12, color: "var(--text-muted)" }}>
                        {emp.department_name ?? "—"}
                      </span>
                    </div>
                    <div style={{ flex: 1 }} />
                    <button
                      onClick={() => handleReactivate(emp)}
                      style={{
                        fontFamily:    "var(--font-heading)",
                        fontSize:      "0.6rem",
                        letterSpacing: "0.1em",
                        textTransform: "uppercase",
                        padding:       "4px 12px",
                        borderRadius:  6,
                        border:        "1.5px solid var(--brand-border)",
                        background:    "transparent",
                        color:         "var(--brand)",
                        cursor:        "pointer",
                      }}
                    >
                      Reactivate
                    </button>
                  </div>
                ))}
              </>
            )}
          </div>
        )}
      </main>

      {/* Create Employee Modal */}
      {showCreate && (
        <div
          style={{
            position: "fixed", inset: 0, zIndex: 50,
            background: "rgba(0,0,0,0.45)",
            display: "flex", alignItems: "center", justifyContent: "center",
            padding: 24,
          }}
          onClick={e => { if (e.target === e.currentTarget) setShowCreate(false); }}
        >
          <div className="card" style={{ width: "100%", maxWidth: 560, padding: "2rem", maxHeight: "90vh", overflowY: "auto" }}>

            <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", marginBottom: 20 }}>
              <h2 style={{ fontFamily: "var(--font-heading)", fontSize: 16, fontWeight: 900, letterSpacing: "0.1em", textTransform: "uppercase", color: "var(--text-primary)", margin: 0 }}>
                Add Employee
              </h2>
              <button
                onClick={() => setShowCreate(false)}
                style={{ background: "none", border: "none", cursor: "pointer", color: "var(--text-muted)", fontSize: 20, lineHeight: 1 }}
              >
                ×
              </button>
            </div>

            {/* Info banner */}
            <div style={{
              padding:      "10px 14px",
              borderRadius: "var(--radius-md)",
              background:   "var(--brand-bg)",
              border:       "1px solid var(--brand-border)",
              fontFamily:   "var(--font-body)",
              fontSize:     13,
              color:        "var(--brand)",
              marginBottom: 20,
            }}>
              This employee will be provisioned in the <strong>Portal</strong>, <strong>TimeWise</strong>, and <strong>SyncFlow</strong> simultaneously.
            </div>

            <form onSubmit={handleCreate} style={{ display: "flex", flexDirection: "column", gap: 14 }}>

              <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 14 }}>
                <div>
                  <label style={label}>Full Name *</label>
                  <input className="input" required placeholder="e.g. Hariprasath Kumar"
                    value={form.full_name} onChange={e => setForm(f => ({ ...f, full_name: e.target.value }))} />
                </div>
                <div>
                  <label style={label}>Email *</label>
                  <input className="input" required type="email" placeholder="e.g. hari@toprock.in"
                    value={form.email} onChange={e => setForm(f => ({ ...f, email: e.target.value }))} />
                </div>
                <div>
                  <label style={label}>Designation</label>
                  <input className="input" placeholder="e.g. HR Manager"
                    value={form.designation} onChange={e => setForm(f => ({ ...f, designation: e.target.value }))} />
                </div>
                <div>
                  <label style={label}>Department</label>
                  <select className="input" style={{ fontFamily: "var(--font-body)" }}
                    value={form.department_id} onChange={e => setForm(f => ({ ...f, department_id: e.target.value }))}>
                    <option value="">— Select —</option>
                    {departments.map(d => <option key={d.id} value={d.id}>{d.name}</option>)}
                  </select>
                </div>
                <div>
                  <label style={label}>Badge / Employee ID</label>
                  <input className="input" placeholder="e.g. LOF-042"
                    value={form.badge_id} onChange={e => setForm(f => ({ ...f, badge_id: e.target.value }))} />
                </div>
                <div>
                  <label style={label}>Phone</label>
                  <input className="input" placeholder="e.g. +91 98765 43210"
                    value={form.phone} onChange={e => setForm(f => ({ ...f, phone: e.target.value }))} />
                </div>
                <div>
                  <label style={label}>Joining Date</label>
                  <input className="input" type="date"
                    value={form.joined_at} onChange={e => setForm(f => ({ ...f, joined_at: e.target.value }))} />
                </div>
                <div>
                  <label style={label}>Platform Role</label>
                  <select className="input" style={{ fontFamily: "var(--font-body)" }}
                    value={form.role} onChange={e => setForm(f => ({ ...f, role: e.target.value }))}>
                    <option value="employee">Employee</option>
                    <option value="manager">Manager</option>
                    <option value="trainer">Trainer</option>
                    <option value="admin">Admin</option>
                  </select>
                </div>
              </div>

              <div>
                <label style={label}>Horilla Employee ID <span style={{ textTransform: "none", fontWeight: 400 }}>(optional — if already in HR system)</span></label>
                <input className="input" placeholder="Horilla employee_employee.id"
                  value={form.horilla_employee_id} onChange={e => setForm(f => ({ ...f, horilla_employee_id: e.target.value }))} />
              </div>

              {formError && (
                <div style={{
                  padding:      "10px 14px",
                  borderRadius: "var(--radius-md)",
                  background:   "var(--accent-bg)",
                  border:       "1px solid var(--accent-border)",
                  fontFamily:   "var(--font-body)",
                  fontSize:     13,
                  color:        "var(--accent)",
                }}>
                  {formError}
                </div>
              )}

              <div style={{ display: "flex", gap: 10, marginTop: 4 }}>
                <button type="button" className="btn"
                  style={{ flex: 1, border: "2px solid var(--border)", color: "var(--text-secondary)", fontSize: "0.7rem" }}
                  onClick={() => setShowCreate(false)}>
                  Cancel
                </button>
                <button type="submit" className="btn btn-primary"
                  style={{ flex: 1, fontSize: "0.7rem" }}
                  disabled={saving}>
                  {saving ? "Creating…" : "Create Globally"}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
}
