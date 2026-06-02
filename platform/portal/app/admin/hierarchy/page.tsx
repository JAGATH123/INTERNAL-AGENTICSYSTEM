"use client";

import { useEffect, useState, useCallback } from "react";
import { useRouter } from "next/navigation";
import { getToken, getRole, apiFetch, logout } from "../../lib/auth";

interface AdminRecord {
  id: string;
  username: string;
  full_name: string | null;
  email: string | null;
  role: string;
  created_by_id: string | null;
  employee_count: number;
}

interface Employee {
  id: number;
  full_name: string;
  email: string;
  designation: string | null;
  department_name: string | null;
  is_active: boolean;
}

const label: React.CSSProperties = {
  fontFamily: "var(--font-heading)",
  fontSize: 10,
  fontWeight: 700,
  letterSpacing: "0.2em",
  color: "var(--text-muted)",
  textTransform: "uppercase",
  display: "block",
  marginBottom: 6,
};

export default function HierarchyPage() {
  const router = useRouter();
  const [admins, setAdmins] = useState<AdminRecord[]>([]);
  const [unassigned, setUnassigned] = useState<Employee[]>([]);
  const [selectedAdmin, setSelectedAdmin] = useState<AdminRecord | null>(null);
  const [adminEmployees, setAdminEmployees] = useState<Employee[]>([]);
  const [loading, setLoading] = useState(true);
  const [toast, setToast] = useState("");
  const [toastType, setToastType] = useState<"ok" | "err">("ok");

  // Create Admin form
  const [showCreate, setShowCreate] = useState(false);
  const [form, setForm] = useState({ full_name: "", email: "", password: "" });
  const [saving, setSaving] = useState(false);
  const [formError, setFormError] = useState("");

  // Assign panel
  const [selectedToAssign, setSelectedToAssign] = useState<number[]>([]);

  useEffect(() => {
    const role = getRole();
    if (!getToken() || role !== "super_admin") {
      router.replace("/login");
    }
  }, [router]);

  const showToast = (msg: string, type: "ok" | "err" = "ok") => {
    setToast(msg);
    setToastType(type);
    setTimeout(() => setToast(""), 5000);
  };

  const loadAdmins = useCallback(async () => {
    setLoading(true);
    try {
      const [admRes, unRes] = await Promise.all([
        apiFetch("/hierarchy/admins"),
        apiFetch("/hierarchy/unassigned"),
      ]);
      if (admRes.ok) setAdmins(await admRes.json());
      if (unRes.ok) setUnassigned(await unRes.json());
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { loadAdmins(); }, [loadAdmins]);

  const loadAdminEmployees = useCallback(async (adminId: string) => {
    const res = await apiFetch(`/hierarchy/admins/${adminId}/employees`);
    if (res.ok) setAdminEmployees(await res.json());
  }, []);

  useEffect(() => {
    if (selectedAdmin) loadAdminEmployees(selectedAdmin.id);
    else setAdminEmployees([]);
  }, [selectedAdmin, loadAdminEmployees]);

  // ── Create admin ────────────────────────────────────────────────────────────

  async function handleCreate(e: React.FormEvent) {
    e.preventDefault();
    setFormError(""); setSaving(true);
    try {
      const res = await apiFetch("/hierarchy/admins", {
        method: "POST",
        body: JSON.stringify({
          full_name: form.full_name,
          email: form.email,
          ...(form.password ? { password: form.password } : {}),
        }),
      });
      if (!res.ok) {
        const d = await res.json();
        setFormError(d.detail ?? "Failed to create admin");
        return;
      }
      const created: AdminRecord = await res.json();
      setAdmins(prev => [...prev, created]);
      setShowCreate(false);
      setForm({ full_name: "", email: "", password: "" });
      showToast(`Admin "${created.full_name}" created successfully`);
    } catch {
      setFormError("Server error — please try again");
    } finally {
      setSaving(false);
    }
  }

  // ── Demote admin ────────────────────────────────────────────────────────────

  async function handleDemote(admin: AdminRecord) {
    if (!confirm(`Demote "${admin.full_name}" from Admin? Their employees will be unassigned.`)) return;
    const res = await apiFetch(`/hierarchy/admins/${admin.id}`, { method: "DELETE" });
    if (res.ok || res.status === 204) {
      setAdmins(prev => prev.filter(a => a.id !== admin.id));
      if (selectedAdmin?.id === admin.id) setSelectedAdmin(null);
      showToast(`${admin.full_name} demoted to Employee`);
      loadAdmins();
    } else {
      showToast("Failed to demote admin", "err");
    }
  }

  // ── Assign employees ────────────────────────────────────────────────────────

  async function handleAssign() {
    if (!selectedAdmin || selectedToAssign.length === 0) return;
    const res = await apiFetch(`/hierarchy/admins/${selectedAdmin.id}/assign`, {
      method: "POST",
      body: JSON.stringify({ employee_ids: selectedToAssign }),
    });
    if (res.ok || res.status === 204) {
      setSelectedToAssign([]);
      showToast(`${selectedToAssign.length} employee(s) assigned to ${selectedAdmin.full_name}`);
      await Promise.all([loadAdmins(), loadAdminEmployees(selectedAdmin.id)]);
      const unRes = await apiFetch("/hierarchy/unassigned");
      if (unRes.ok) setUnassigned(await unRes.json());
    } else {
      showToast("Failed to assign employees", "err");
    }
  }

  // ── Unassign employee ───────────────────────────────────────────────────────

  async function handleUnassign(adminId: string, empId: number, empName: string) {
    const res = await apiFetch(`/hierarchy/admins/${adminId}/employees/${empId}`, { method: "DELETE" });
    if (res.ok || res.status === 204) {
      setAdminEmployees(prev => prev.filter(e => e.id !== empId));
      showToast(`${empName} unassigned`);
      await loadAdmins();
      const unRes = await apiFetch("/hierarchy/unassigned");
      if (unRes.ok) setUnassigned(await unRes.json());
    }
  }

  const toggleAssign = (id: number) =>
    setSelectedToAssign(prev =>
      prev.includes(id) ? prev.filter(i => i !== id) : [...prev, id]
    );

  // ── Render ──────────────────────────────────────────────────────────────────

  return (
    <div style={{ minHeight: "100vh", background: "var(--bg-primary)" }}>
      {/* Header */}
      <header style={{
        background: "var(--bg-white)", borderBottom: "2px solid var(--border)",
        padding: "1rem 2rem", display: "flex", alignItems: "center", justifyContent: "space-between",
      }}>
        <div style={{ display: "flex", alignItems: "center", gap: 16 }}>
          <a href="/dashboard" style={{
            fontFamily: "var(--font-heading)", fontSize: 11, letterSpacing: "0.15em",
            color: "var(--text-muted)", textDecoration: "none",
          }}>← Dashboard</a>
          <span style={{ color: "var(--border)" }}>|</span>
          <div>
            <p style={{ fontFamily: "var(--font-heading)", fontSize: 10, letterSpacing: "0.3em", color: "var(--text-muted)", textTransform: "uppercase", margin: 0 }}>
              LOF Internal · SuperAdmin
            </p>
            <h1 style={{ fontFamily: "var(--font-heading)", fontSize: 18, fontWeight: 900, letterSpacing: "0.1em", textTransform: "uppercase", color: "var(--brand)", margin: 0 }}>
              Admin Hierarchy
            </h1>
          </div>
        </div>
        <div style={{ display: "flex", gap: 10 }}>
          <button className="btn btn-primary" style={{ fontSize: "0.7rem", padding: "0.5rem 1.2rem" }}
            onClick={() => { setShowCreate(true); setFormError(""); setForm({ full_name: "", email: "", password: "" }); }}>
            + Create Admin
          </button>
          <button className="btn" style={{ fontSize: "0.7rem", padding: "0.5rem 1rem", border: "2px solid var(--border)", color: "var(--text-secondary)" }}
            onClick={() => { logout(); router.replace("/login"); }}>
            Sign Out
          </button>
        </div>
      </header>

      <main style={{ maxWidth: 1200, margin: "0 auto", padding: "2rem 1.5rem" }}>

        {/* Toast */}
        {toast && (
          <div style={{
            marginBottom: 16, padding: "12px 18px", borderRadius: "var(--radius-md)",
            background: toastType === "ok" ? "rgba(5,150,105,0.08)" : "rgba(220,38,38,0.08)",
            border: `1px solid ${toastType === "ok" ? "rgba(5,150,105,0.25)" : "rgba(220,38,38,0.25)"}`,
            fontFamily: "var(--font-body)", fontSize: 14,
            color: toastType === "ok" ? "#059669" : "#dc2626",
          }}>
            {toast}
          </div>
        )}

        {/* Stats */}
        <div style={{ display: "grid", gridTemplateColumns: "repeat(3, 1fr)", gap: 12, marginBottom: 24 }}>
          {[
            { label: "Total Admins", value: admins.length },
            { label: "Total Assigned", value: admins.reduce((s, a) => s + a.employee_count, 0) },
            { label: "Unassigned", value: unassigned.length },
          ].map(s => (
            <div key={s.label} className="card" style={{ padding: "1rem 1.25rem" }}>
              <div style={{ fontFamily: "var(--font-heading)", fontSize: 28, fontWeight: 900, color: "var(--brand)", lineHeight: 1 }}>{s.value}</div>
              <div style={{ fontFamily: "var(--font-heading)", fontSize: 10, letterSpacing: "0.15em", textTransform: "uppercase", color: "var(--text-muted)", marginTop: 4 }}>{s.label}</div>
            </div>
          ))}
        </div>

        {/* Two-column layout */}
        <div style={{ display: "grid", gridTemplateColumns: "340px 1fr", gap: 20 }}>

          {/* LEFT — Admin list */}
          <div className="card" style={{ padding: "1.25rem", height: "fit-content" }}>
            <p style={{ ...label, marginBottom: 14 }}>Admins ({admins.length})</p>
            {loading ? (
              <p style={{ fontFamily: "var(--font-body)", fontSize: 13, color: "var(--text-muted)" }}>Loading…</p>
            ) : admins.length === 0 ? (
              <p style={{ fontFamily: "var(--font-body)", fontSize: 13, color: "var(--text-muted)" }}>
                No admins yet. Create one with the button above.
              </p>
            ) : (
              <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
                {admins.map(admin => (
                  <div
                    key={admin.id}
                    onClick={() => setSelectedAdmin(selectedAdmin?.id === admin.id ? null : admin)}
                    style={{
                      padding: "12px 14px", borderRadius: "var(--radius-md)",
                      border: `1.5px solid ${selectedAdmin?.id === admin.id ? "var(--brand)" : "var(--border)"}`,
                      background: selectedAdmin?.id === admin.id ? "var(--brand-bg)" : "var(--bg-primary)",
                      cursor: "pointer", transition: "all 0.15s",
                    }}
                  >
                    <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between" }}>
                      <div>
                        <p style={{ fontFamily: "var(--font-heading)", fontWeight: 700, fontSize: 13, color: "var(--text-primary)", margin: 0 }}>
                          {admin.full_name ?? admin.username}
                        </p>
                        <p style={{ fontFamily: "var(--font-mono)", fontSize: 11, color: "var(--text-muted)", margin: "2px 0 0" }}>
                          {admin.email ?? admin.username}
                        </p>
                      </div>
                      <div style={{ display: "flex", flexDirection: "column", alignItems: "flex-end", gap: 4 }}>
                        <span style={{
                          fontFamily: "var(--font-heading)", fontSize: "0.55rem", fontWeight: 700,
                          letterSpacing: "0.12em", textTransform: "uppercase",
                          padding: "2px 8px", borderRadius: 999,
                          background: "var(--brand-bg)", color: "var(--brand)", border: "1px solid var(--brand-border)",
                        }}>
                          {admin.employee_count} users
                        </span>
                      </div>
                    </div>
                    <div style={{ display: "flex", gap: 6, marginTop: 8 }}>
                      <button
                        onClick={e => { e.stopPropagation(); handleDemote(admin); }}
                        style={{
                          fontFamily: "var(--font-heading)", fontSize: "0.55rem", letterSpacing: "0.1em",
                          textTransform: "uppercase", padding: "3px 10px", borderRadius: 6,
                          border: "1.5px solid var(--accent-border)", background: "transparent",
                          color: "var(--accent)", cursor: "pointer",
                        }}
                      >
                        Demote
                      </button>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>

          {/* RIGHT — Selected admin panel */}
          <div>
            {!selectedAdmin ? (
              <div className="card" style={{ padding: "3rem", textAlign: "center" }}>
                <p style={{ fontFamily: "var(--font-heading)", fontSize: 13, letterSpacing: "0.1em", textTransform: "uppercase", color: "var(--text-muted)" }}>
                  Select an admin on the left to manage their users
                </p>
              </div>
            ) : (
              <div style={{ display: "flex", flexDirection: "column", gap: 16 }}>

                {/* Assigned employees */}
                <div className="card" style={{ padding: "1.25rem" }}>
                  <p style={{ ...label, marginBottom: 14 }}>
                    {selectedAdmin.full_name}'s Employees ({adminEmployees.length})
                  </p>
                  {adminEmployees.length === 0 ? (
                    <p style={{ fontFamily: "var(--font-body)", fontSize: 13, color: "var(--text-muted)" }}>
                      No employees assigned yet. Assign from the panel below.
                    </p>
                  ) : (
                    <div style={{ display: "flex", flexDirection: "column", gap: 6 }}>
                      {adminEmployees.map(emp => (
                        <div key={emp.id} style={{
                          display: "flex", alignItems: "center", justifyContent: "space-between",
                          padding: "8px 12px", borderRadius: "var(--radius-md)",
                          background: "var(--bg-primary)", border: "1px solid var(--border)",
                        }}>
                          <div>
                            <span style={{ fontFamily: "var(--font-heading)", fontSize: 13, fontWeight: 700, color: "var(--text-primary)" }}>
                              {emp.full_name}
                            </span>
                            <span style={{ fontFamily: "var(--font-mono)", fontSize: 11, color: "var(--text-muted)", marginLeft: 10 }}>
                              {emp.email}
                            </span>
                            {emp.designation && (
                              <span style={{ fontFamily: "var(--font-body)", fontSize: 11, color: "var(--text-secondary)", marginLeft: 8 }}>
                                · {emp.designation}
                              </span>
                            )}
                          </div>
                          <button
                            onClick={() => handleUnassign(selectedAdmin.id, emp.id, emp.full_name)}
                            style={{
                              fontFamily: "var(--font-heading)", fontSize: "0.55rem", letterSpacing: "0.1em",
                              textTransform: "uppercase", padding: "3px 10px", borderRadius: 6,
                              border: "1.5px solid var(--accent-border)", background: "transparent",
                              color: "var(--accent)", cursor: "pointer",
                            }}
                          >
                            Remove
                          </button>
                        </div>
                      ))}
                    </div>
                  )}
                </div>

                {/* Unassigned pool to assign */}
                {unassigned.length > 0 && (
                  <div className="card" style={{ padding: "1.25rem" }}>
                    <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", marginBottom: 14 }}>
                      <p style={{ ...label, margin: 0 }}>
                        Unassigned Employees ({unassigned.length})
                      </p>
                      {selectedToAssign.length > 0 && (
                        <button
                          className="btn btn-primary"
                          style={{ fontSize: "0.65rem", padding: "0.4rem 1rem" }}
                          onClick={handleAssign}
                        >
                          Assign {selectedToAssign.length} to {selectedAdmin.full_name}
                        </button>
                      )}
                    </div>
                    <div style={{ display: "flex", flexDirection: "column", gap: 6 }}>
                      {unassigned.map(emp => (
                        <div
                          key={emp.id}
                          onClick={() => toggleAssign(emp.id)}
                          style={{
                            display: "flex", alignItems: "center", gap: 12,
                            padding: "8px 12px", borderRadius: "var(--radius-md)",
                            border: `1.5px solid ${selectedToAssign.includes(emp.id) ? "var(--brand)" : "var(--border)"}`,
                            background: selectedToAssign.includes(emp.id) ? "var(--brand-bg)" : "var(--bg-primary)",
                            cursor: "pointer", transition: "all 0.15s",
                          }}
                        >
                          <input
                            type="checkbox"
                            checked={selectedToAssign.includes(emp.id)}
                            onChange={() => toggleAssign(emp.id)}
                            onClick={e => e.stopPropagation()}
                            style={{ accentColor: "var(--brand)", width: 14, height: 14 }}
                          />
                          <div>
                            <span style={{ fontFamily: "var(--font-heading)", fontSize: 13, fontWeight: 700, color: "var(--text-primary)" }}>
                              {emp.full_name}
                            </span>
                            <span style={{ fontFamily: "var(--font-mono)", fontSize: 11, color: "var(--text-muted)", marginLeft: 10 }}>
                              {emp.email}
                            </span>
                            {emp.department_name && (
                              <span style={{
                                fontFamily: "var(--font-heading)", fontSize: "0.55rem", fontWeight: 700,
                                letterSpacing: "0.12em", textTransform: "uppercase",
                                padding: "2px 8px", borderRadius: 999, marginLeft: 8,
                                background: "var(--brand-bg)", color: "var(--brand)", border: "1px solid var(--brand-border)",
                              }}>
                                {emp.department_name}
                              </span>
                            )}
                          </div>
                        </div>
                      ))}
                    </div>
                  </div>
                )}
              </div>
            )}
          </div>
        </div>
      </main>

      {/* Create Admin Modal */}
      {showCreate && (
        <div
          style={{ position: "fixed", inset: 0, zIndex: 50, background: "rgba(0,0,0,0.45)", display: "flex", alignItems: "center", justifyContent: "center", padding: 24 }}
          onClick={e => { if (e.target === e.currentTarget) setShowCreate(false); }}
        >
          <div className="card" style={{ width: "100%", maxWidth: 480, padding: "2rem" }}>
            <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", marginBottom: 20 }}>
              <h2 style={{ fontFamily: "var(--font-heading)", fontSize: 16, fontWeight: 900, letterSpacing: "0.1em", textTransform: "uppercase", color: "var(--text-primary)", margin: 0 }}>
                Create Admin
              </h2>
              <button onClick={() => setShowCreate(false)} style={{ background: "none", border: "none", cursor: "pointer", color: "var(--text-muted)", fontSize: 20 }}>×</button>
            </div>

            <div style={{ padding: "10px 14px", borderRadius: "var(--radius-md)", background: "var(--brand-bg)", border: "1px solid var(--brand-border)", fontFamily: "var(--font-body)", fontSize: 13, color: "var(--brand)", marginBottom: 20 }}>
              The new admin will be provisioned in the Portal. Assign them employees after creation.
            </div>

            <form onSubmit={handleCreate} style={{ display: "flex", flexDirection: "column", gap: 14 }}>
              <div>
                <label style={label}>Full Name *</label>
                <input className="input" required placeholder="e.g. Ravi Kumar"
                  value={form.full_name} onChange={e => setForm(f => ({ ...f, full_name: e.target.value }))} />
              </div>
              <div>
                <label style={label}>Email *</label>
                <input className="input" required type="email" placeholder="e.g. ravi@toprock.in"
                  value={form.email} onChange={e => setForm(f => ({ ...f, email: e.target.value }))} />
              </div>
              <div>
                <label style={label}>Password <span style={{ textTransform: "none", fontWeight: 400 }}>(leave blank to auto-generate)</span></label>
                <input className="input" type="password" placeholder="Auto-generated if empty"
                  value={form.password} onChange={e => setForm(f => ({ ...f, password: e.target.value }))} />
              </div>

              {formError && (
                <div style={{ padding: "10px 14px", borderRadius: "var(--radius-md)", background: "var(--accent-bg)", border: "1px solid var(--accent-border)", fontFamily: "var(--font-body)", fontSize: 13, color: "var(--accent)" }}>
                  {formError}
                </div>
              )}

              <div style={{ display: "flex", gap: 10, marginTop: 4 }}>
                <button type="button" className="btn" style={{ flex: 1, border: "2px solid var(--border)", color: "var(--text-secondary)", fontSize: "0.7rem" }}
                  onClick={() => setShowCreate(false)}>Cancel</button>
                <button type="submit" className="btn btn-primary" style={{ flex: 1, fontSize: "0.7rem" }} disabled={saving}>
                  {saving ? "Creating…" : "Create Admin"}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
}
