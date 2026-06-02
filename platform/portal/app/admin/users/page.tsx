"use client";
import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { getToken, getRole, apiFetch, logout } from "../../lib/auth";

const ALL_APPS = [
  { slug: "feedback",  name: "Feedback"  },
  { slug: "qc",        name: "QC"        },
  { slug: "timesheet", name: "Timesheet" },
  { slug: "hr",        name: "HR"        },
  { slug: "syncflow",  name: "SyncFlow"  },
];

type User = {
  id: string;
  username: string;
  full_name: string | null;
  role: string;
  created_at: string;
};

const EMPTY_FORM = { username: "", full_name: "", password: "", role: "trainer" };

export default function AdminUsersPage() {
  const router = useRouter();
  const [users, setUsers]       = useState<User[]>([]);
  const [userApps, setUserApps] = useState<Record<string, string[]>>({});
  const [loading, setLoading]   = useState(true);
  const [showCreate, setShowCreate] = useState(false);
  const [form, setForm]         = useState(EMPTY_FORM);
  const [formError, setFormError] = useState("");
  const [saving, setSaving]     = useState(false);
  const [toggling, setToggling] = useState<string>(""); // "userId:slug"

  useEffect(() => {
    const role = getRole();
    if (!getToken() || (role !== "admin" && role !== "super_admin")) {
      router.replace("/login");
      return;
    }
    loadAll();
  }, []);

  async function loadAll() {
    setLoading(true);
    try {
      const res  = await apiFetch("/auth/users");
      const data: User[] = await res.json();
      setUsers(data);

      const appsMap: Record<string, string[]> = {};
      await Promise.all(
        data.map(async (u) => {
          const r = await apiFetch(`/auth/users/${u.id}/apps`);
          const d = await r.json();
          appsMap[u.id] = d.apps ?? [];
        })
      );
      setUserApps(appsMap);
    } finally {
      setLoading(false);
    }
  }

  async function toggleApp(userId: string, slug: string) {
    const key      = `${userId}:${slug}`;
    const current  = (userApps[userId] ?? []).includes(slug);
    setToggling(key);
    try {
      await apiFetch(`/auth/users/${userId}/apps/${slug}`, {
        method: current ? "DELETE" : "POST",
      });
      setUserApps(prev => ({
        ...prev,
        [userId]: current
          ? prev[userId].filter(s => s !== slug)
          : [...(prev[userId] ?? []), slug],
      }));
    } finally {
      setToggling("");
    }
  }

  async function deleteUser(u: User) {
    if (!confirm(`Delete user "${u.username}"? This cannot be undone.`)) return;
    await apiFetch(`/auth/users/${u.id}`, { method: "DELETE" });
    setUsers(prev => prev.filter(x => x.id !== u.id));
  }

  async function handleCreate(e: React.FormEvent) {
    e.preventDefault();
    setFormError(""); setSaving(true);
    try {
      const res = await apiFetch("/auth/users", {
        method: "POST",
        body: JSON.stringify(form),
      });
      if (!res.ok) {
        const d = await res.json();
        setFormError(d.detail ?? "Failed to create user");
        return;
      }
      setShowCreate(false);
      setForm(EMPTY_FORM);
      await loadAll();
    } catch {
      setFormError("Server error — please try again");
    } finally {
      setSaving(false);
    }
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

  return (
    <div style={{ minHeight: "100vh", background: "var(--bg-primary)" }}>

      {/* Header */}
      <header style={{
        background: "var(--bg-white)",
        borderBottom: "2px solid var(--border)",
        padding: "1rem 2rem",
        display: "flex",
        alignItems: "center",
        justifyContent: "space-between",
      }}>
        <div style={{ display: "flex", alignItems: "center", gap: 16 }}>
          <a
            href="/dashboard"
            style={{
              fontFamily: "var(--font-heading)",
              fontSize: 11,
              letterSpacing: "0.15em",
              color: "var(--text-muted)",
              textDecoration: "none",
              display: "flex",
              alignItems: "center",
              gap: 6,
            }}
          >
            ← Dashboard
          </a>
          <span style={{ color: "var(--border)" }}>|</span>
          <div>
            <p style={{ fontFamily: "var(--font-heading)", fontSize: 10, letterSpacing: "0.3em", color: "var(--text-muted)", textTransform: "uppercase" }}>
              LOF Internal
            </p>
            <h1 style={{ fontFamily: "var(--font-heading)", fontSize: 18, fontWeight: 900, letterSpacing: "0.1em", textTransform: "uppercase", color: "var(--brand)", margin: 0 }}>
              User Management
            </h1>
          </div>
        </div>
        <div style={{ display: "flex", gap: 10 }}>
          <button
            className="btn btn-primary"
            style={{ fontSize: "0.7rem", padding: "0.5rem 1.2rem" }}
            onClick={() => { setShowCreate(true); setFormError(""); setForm(EMPTY_FORM); }}
          >
            + New User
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

      <main style={{ maxWidth: 1100, margin: "0 auto", padding: "2rem 1.5rem" }}>

        {loading ? (
          <div style={{ display: "grid", gap: 12 }}>
            {[1,2,3].map(i => (
              <div key={i} className="card" style={{ height: 80, animation: "pulse 1.5s infinite" }} />
            ))}
          </div>
        ) : users.length === 0 ? (
          <div className="card" style={{ padding: "3rem", textAlign: "center" }}>
            <p style={{ fontFamily: "var(--font-body)", color: "var(--text-muted)" }}>No users found.</p>
          </div>
        ) : (
          <div style={{ display: "flex", flexDirection: "column", gap: 12 }}>
            {users.map(u => {
              const assigned = userApps[u.id] ?? [];
              const isAdmin  = u.role === "admin";
              return (
                <div
                  key={u.id}
                  className="card"
                  style={{ padding: "1.25rem 1.5rem", display: "flex", alignItems: "center", gap: 20, flexWrap: "wrap" }}
                >
                  {/* User info */}
                  <div style={{ flex: "0 0 220px", minWidth: 0 }}>
                    <p style={{ fontFamily: "var(--font-heading)", fontWeight: 700, fontSize: 14, letterSpacing: "0.05em", color: "var(--text-primary)", margin: 0 }}>
                      {u.full_name || u.username}
                    </p>
                    <p style={{ fontFamily: "var(--font-mono)", fontSize: 11, color: "var(--text-muted)", margin: "2px 0 0" }}>
                      @{u.username}
                    </p>
                  </div>

                  {/* Role badge */}
                  <div style={{ flex: "0 0 80px" }}>
                    <span style={{
                      fontFamily: "var(--font-heading)",
                      fontSize: "0.6rem",
                      fontWeight: 700,
                      letterSpacing: "0.15em",
                      textTransform: "uppercase",
                      padding: "3px 10px",
                      borderRadius: 999,
                      background: isAdmin ? "rgba(28,77,140,0.1)" : "rgba(5,150,105,0.1)",
                      color: isAdmin ? "var(--brand)" : "#059669",
                      border: `1px solid ${isAdmin ? "rgba(28,77,140,0.25)" : "rgba(5,150,105,0.25)"}`,
                    }}>
                      {u.role}
                    </span>
                  </div>

                  {/* App toggles */}
                  <div style={{ flex: 1, display: "flex", flexWrap: "wrap", gap: 8 }}>
                    {isAdmin ? (
                      <span style={{ fontFamily: "var(--font-heading)", fontSize: "0.65rem", letterSpacing: "0.1em", color: "var(--brand)", textTransform: "uppercase" }}>
                        All apps (admin)
                      </span>
                    ) : (
                      ALL_APPS.map(app => {
                        const active  = assigned.includes(app.slug);
                        const loading = toggling === `${u.id}:${app.slug}`;
                        return (
                          <button
                            key={app.slug}
                            disabled={loading}
                            onClick={() => toggleApp(u.id, app.slug)}
                            style={{
                              fontFamily: "var(--font-heading)",
                              fontSize: "0.6rem",
                              fontWeight: 700,
                              letterSpacing: "0.12em",
                              textTransform: "uppercase",
                              padding: "4px 12px",
                              borderRadius: 6,
                              border: `1.5px solid ${active ? "var(--brand)" : "var(--border)"}`,
                              background: active ? "var(--brand)" : "transparent",
                              color: active ? "#fff" : "var(--text-muted)",
                              cursor: loading ? "wait" : "pointer",
                              opacity: loading ? 0.6 : 1,
                              transition: "all 0.15s",
                            }}
                          >
                            {app.name}
                          </button>
                        );
                      })
                    )}
                  </div>

                  {/* Delete */}
                  {!isAdmin && (
                    <button
                      onClick={() => deleteUser(u)}
                      style={{
                        fontFamily: "var(--font-heading)",
                        fontSize: "0.6rem",
                        letterSpacing: "0.1em",
                        textTransform: "uppercase",
                        padding: "4px 12px",
                        borderRadius: 6,
                        border: "1.5px solid var(--accent-border)",
                        background: "transparent",
                        color: "var(--accent)",
                        cursor: "pointer",
                        transition: "all 0.15s",
                        flexShrink: 0,
                      }}
                    >
                      Delete
                    </button>
                  )}
                </div>
              );
            })}
          </div>
        )}
      </main>

      {/* Create User Modal */}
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
          <div className="card" style={{ width: "100%", maxWidth: 440, padding: "2rem" }}>
            <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", marginBottom: 24 }}>
              <h2 style={{ fontFamily: "var(--font-heading)", fontSize: 16, fontWeight: 900, letterSpacing: "0.1em", textTransform: "uppercase", color: "var(--text-primary)", margin: 0 }}>
                New User
              </h2>
              <button
                onClick={() => setShowCreate(false)}
                style={{ background: "none", border: "none", cursor: "pointer", color: "var(--text-muted)", fontSize: 20, lineHeight: 1 }}
              >
                ×
              </button>
            </div>

            <form onSubmit={handleCreate} style={{ display: "flex", flexDirection: "column", gap: 14 }}>
              <div>
                <label style={label}>Full Name</label>
                <input
                  className="input"
                  placeholder="e.g. John Smith"
                  value={form.full_name}
                  onChange={e => setForm(f => ({ ...f, full_name: e.target.value }))}
                />
              </div>
              <div>
                <label style={label}>Username</label>
                <input
                  className="input"
                  required
                  placeholder="e.g. jsmith"
                  value={form.username}
                  onChange={e => setForm(f => ({ ...f, username: e.target.value }))}
                />
              </div>
              <div>
                <label style={label}>Password</label>
                <input
                  className="input"
                  required
                  type="password"
                  placeholder="Set a password"
                  value={form.password}
                  onChange={e => setForm(f => ({ ...f, password: e.target.value }))}
                />
              </div>
              <div>
                <label style={label}>Role</label>
                <select
                  className="input"
                  value={form.role}
                  onChange={e => setForm(f => ({ ...f, role: e.target.value }))}
                  style={{ fontFamily: "var(--font-body)" }}
                >
                  <option value="trainer">Trainer</option>
                  <option value="admin">Admin</option>
                </select>
              </div>

              {formError && (
                <div style={{
                  background: "var(--red-bg, #fdf3f2)",
                  border: "1px solid var(--red-border, #f5b4ae)",
                  borderRadius: "var(--radius-md)",
                  padding: "10px 14px",
                  fontFamily: "var(--font-body)",
                  fontSize: 13,
                  color: "var(--accent)",
                }}>
                  {formError}
                </div>
              )}

              <div style={{ display: "flex", gap: 10, marginTop: 6 }}>
                <button
                  type="button"
                  className="btn"
                  style={{ flex: 1, border: "2px solid var(--border)", color: "var(--text-secondary)", fontSize: "0.7rem" }}
                  onClick={() => setShowCreate(false)}
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  className="btn btn-primary"
                  style={{ flex: 1, fontSize: "0.7rem" }}
                  disabled={saving}
                >
                  {saving ? "Creating…" : "Create User"}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
}
