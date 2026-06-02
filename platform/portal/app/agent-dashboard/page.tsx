"use client";

import { useEffect, useState, useCallback, Suspense } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { getToken, getRole, getName, logout, apiFetch } from "../lib/auth";

// ── Types ─────────────────────────────────────────────────────────────────────

interface Approval {
  id: string;
  run_id: string;
  approval_type: "budget_override_hr" | "budget_override_admin" | "vendor_selection";
  requested_from: string;
  context: Record<string, unknown>;
  decision: string;
  requested_at: string;
  deadline: string | null;
  metadata?: Record<string, unknown>;
}

interface Run {
  run_id: string;
  status: "running" | "waiting_for_human" | "completed" | "failed";
  created_at: string;
  completed_at: string | null;
  metadata: {
    employee_name?: string;
    travel_from?: string;
    travel_to?: string;
    departure_date?: string;
    travel_type?: string;
    travel_class?: string;
  };
  pending_approvals: number;
}

interface RegisterEntry {
  id: string;
  run_id: string;
  employee_name: string;
  department: string;
  travel_type: string;
  route: string;
  departure_date: string;
  return_date: string;
  booked_via: string;
  agency_name: string | null;
  total_cost: number;
  status: string;
  created_at: string;
}

interface HorillaRequest {
  id: number;
  employee_name: string;
  department: string;
  travel_from: string;
  travel_to: string;
  departure_date: string;
  return_date: string;
  travel_type: string;
  travel_class: string;
  estimated_cost: number;
  purpose: string;
  status: string;
}

// ── Helpers ───────────────────────────────────────────────────────────────────

function fmt(dt: string | null) {
  if (!dt) return "—";
  return new Date(dt).toLocaleString("en-IN", {
    day: "2-digit", month: "short", year: "numeric",
    hour: "2-digit", minute: "2-digit",
  });
}

function fmtDate(d: string | null) {
  if (!d) return "—";
  return new Date(d).toLocaleDateString("en-IN", {
    day: "2-digit", month: "short", year: "numeric",
  });
}

function approvalLabel(type: string) {
  switch (type) {
    case "budget_override_hr":    return "HR Budget Review";
    case "budget_override_admin": return "Admin Budget Approval";
    case "vendor_selection":      return "Vendor Selection";
    default: return type;
  }
}

function statusChip(status: string) {
  const map: Record<string, { bg: string; color: string; label: string }> = {
    running:            { bg: "#eff6ff", color: "#3b82f6", label: "Running" },
    waiting_for_human:  { bg: "#fef3c7", color: "#d97706", label: "Awaiting Approval" },
    completed:          { bg: "#ecfdf5", color: "#059669", label: "Completed" },
    failed:             { bg: "#fef2f2", color: "#ef4444", label: "Failed" },
  };
  const s = map[status] ?? { bg: "#f3f4f6", color: "#6b7280", label: status };
  return (
    <span
      className="px-2 py-0.5 rounded-full text-xs font-bold uppercase tracking-wider border"
      style={{ background: s.bg, color: s.color, borderColor: s.color + "44",
               fontFamily: "var(--font-heading)", fontSize: "0.6rem" }}
    >
      {s.label}
    </span>
  );
}

// ── Decision Panel ─────────────────────────────────────────────────────────────

function DecisionPanel({
  approval,
  agencies,
  onDecide,
}: {
  approval: Approval;
  agencies: { id: string; name: string }[];
  onDecide: (id: string, decision: string, note: string) => Promise<void>;
}) {
  const [note, setNote]       = useState("");
  const [busy, setBusy]       = useState(false);
  const [done, setDone]       = useState(false);
  const ctx = approval.context as Record<string, unknown>;

  async function decide(decision: string) {
    setBusy(true);
    try {
      await onDecide(approval.id, decision, note);
      setDone(true);
    } finally {
      setBusy(false);
    }
  }

  if (done) {
    return (
      <div className="mt-3 p-3 rounded-lg text-center text-sm font-semibold"
           style={{ background: "#ecfdf5", color: "#059669", fontFamily: "var(--font-body)" }}>
        Decision submitted — agent is resuming...
      </div>
    );
  }

  const isBudget   = approval.approval_type.startsWith("budget_override");
  const isVendor   = approval.approval_type === "vendor_selection";

  // Helper: cast unknown → string safely
  const s  = (v: unknown) => (v != null ? String(v) : "");
  const n  = (v: unknown) => (v != null ? Number(v) : 0);
  const ok = (v: unknown) => v != null && v !== "";

  return (
    <div className="mt-4 space-y-3 border-t pt-4" style={{ borderColor: "var(--border)" }}>
      {/* Context summary */}
      <div className="grid grid-cols-2 gap-2 text-xs" style={{ fontFamily: "var(--font-body)" }}>
        {ok(ctx.employee_name)  && <div><span style={{ color: "var(--text-muted)" }}>Employee: </span><strong>{s(ctx.employee_name)}</strong></div>}
        {ok(ctx.route)          && <div><span style={{ color: "var(--text-muted)" }}>Route: </span><strong>{s(ctx.route)}</strong></div>}
        {ok(ctx.departure_date) && <div><span style={{ color: "var(--text-muted)" }}>Departure: </span><strong>{s(ctx.departure_date)}</strong></div>}
        {ok(ctx.budget_limit) && (
          <div><span style={{ color: "var(--text-muted)" }}>Budget Limit: </span>
            <strong>₹{n(ctx.budget_limit).toLocaleString("en-IN")}</strong>
          </div>
        )}
        {ok(ctx.estimated_cost) && (
          <div><span style={{ color: "var(--text-muted)" }}>Estimated Cost: </span>
            <strong style={{ color: "#ef4444" }}>₹{n(ctx.estimated_cost).toLocaleString("en-IN")}</strong>
          </div>
        )}
        {ok(ctx.overage) && (
          <div><span style={{ color: "var(--text-muted)" }}>Overage: </span>
            <strong style={{ color: "#ef4444" }}>₹{n(ctx.overage).toLocaleString("en-IN")}</strong>
          </div>
        )}
        {ok(ctx.online_price) && (
          <div><span style={{ color: "var(--text-muted)" }}>Online Price: </span>
            <strong>₹{n(ctx.online_price).toLocaleString("en-IN")}</strong>
          </div>
        )}
        {ok(ctx.recommendation) && (
          <div><span style={{ color: "var(--text-muted)" }}>Recommendation: </span>
            <strong style={{ color: "var(--brand)" }}>{s(ctx.recommendation)}</strong>
          </div>
        )}
        {ok(ctx.saving_vs_online) && n(ctx.saving_vs_online) > 0 && (
          <div><span style={{ color: "var(--text-muted)" }}>Saving: </span>
            <strong style={{ color: "#059669" }}>₹{n(ctx.saving_vs_online).toLocaleString("en-IN")}</strong>
          </div>
        )}
      </div>

      {/* Claude AI Recommendation Rationale */}
      {ok(ctx.recommendation_rationale) && (
        <div className="rounded-lg p-3 text-xs"
             style={{ background: "var(--brand-bg)", border: "1px solid var(--brand-border)" }}>
          <div className="flex items-center gap-1.5 mb-1">
            <span style={{ color: "var(--brand)", fontFamily: "var(--font-heading)",
                           fontSize: "0.6rem", fontWeight: "bold", textTransform: "uppercase",
                           letterSpacing: "0.1em" }}>
              Claude AI Recommendation
            </span>
            <span className="px-1.5 py-0.5 rounded text-white"
                  style={{ background: "var(--brand)", fontSize: "0.55rem",
                           fontFamily: "var(--font-heading)", fontWeight: "bold" }}>
              AI
            </span>
          </div>
          <p style={{ fontFamily: "var(--font-body)", color: "var(--text-primary)", lineHeight: "1.5" }}>
            {s(ctx.recommendation_rationale)}
          </p>
          {Array.isArray(ctx.recommendation_factors) && (ctx.recommendation_factors as string[]).length > 0 && (
            <ul className="mt-2 space-y-0.5">
              {(ctx.recommendation_factors as string[]).map((f, i) => (
                <li key={i} style={{ color: "var(--text-secondary)", fontFamily: "var(--font-body)" }}>
                  · {f}
                </li>
              ))}
            </ul>
          )}
        </div>
      )}

      {/* Claude AI Budget Alternatives */}
      {Array.isArray(ctx.ai_alternatives) && (ctx.ai_alternatives as string[]).length > 0 && (
        <div className="rounded-lg p-3 text-xs"
             style={{ background: "#fef3c7", border: "1px solid #fcd34d" }}>
          <div className="flex items-center gap-1.5 mb-1">
            <span style={{ color: "#d97706", fontFamily: "var(--font-heading)",
                           fontSize: "0.6rem", fontWeight: "bold", textTransform: "uppercase",
                           letterSpacing: "0.1em" }}>
              Claude AI — Cost Saving Alternatives
            </span>
          </div>
          {ok(ctx.ai_summary) && (
            <p className="mb-2" style={{ fontFamily: "var(--font-body)", color: "#92400e" }}>
              {s(ctx.ai_summary)}
            </p>
          )}
          <ul className="space-y-1">
            {(ctx.ai_alternatives as string[]).map((alt, i) => (
              <li key={i} style={{ color: "#78350f", fontFamily: "var(--font-body)" }}>· {alt}</li>
            ))}
          </ul>
        </div>
      )}

      {/* Eligibility flags */}
      {Array.isArray(ctx.eligibility_flags) && (ctx.eligibility_flags as string[]).length > 0 && (
        <div className="rounded-lg p-3 text-xs"
             style={{ background: "#fef2f2", border: "1px solid #fca5a5" }}>
          <div className="mb-1" style={{ color: "#ef4444", fontFamily: "var(--font-heading)",
                                          fontSize: "0.6rem", fontWeight: "bold",
                                          textTransform: "uppercase", letterSpacing: "0.1em" }}>
            Eligibility Flags
          </div>
          <ul className="space-y-0.5">
            {(ctx.eligibility_flags as string[]).map((f, i) => (
              <li key={i} style={{ color: "#991b1b", fontFamily: "var(--font-body)" }}>⚠ {f}</li>
            ))}
          </ul>
        </div>
      )}

      {/* Note input */}
      <div>
        <label className="text-xs uppercase tracking-wider block mb-1"
               style={{ fontFamily: "var(--font-heading)", color: "var(--text-muted)" }}>
          {isBudget ? "Business Justification / Reason" : "Decision Note (optional)"}
        </label>
        <textarea
          className="w-full border rounded-lg p-2 text-sm resize-none"
          style={{ fontFamily: "var(--font-body)", borderColor: "var(--border)",
                   background: "var(--bg-secondary)", color: "var(--text-primary)",
                   minHeight: "60px" }}
          placeholder={isBudget ? "Enter business reason for exceeding budget..." : "Add a note..."}
          value={note}
          onChange={e => setNote(e.target.value)}
          disabled={busy}
        />
      </div>

      {/* Action buttons */}
      <div className="flex flex-wrap gap-2">
        {isBudget && (
          <>
            <button
              onClick={() => decide("approved")}
              disabled={busy}
              className="px-4 py-2 rounded-lg text-xs font-bold uppercase tracking-wider transition-all"
              style={{ background: "var(--brand)", color: "#fff", fontFamily: "var(--font-heading)",
                       opacity: busy ? 0.6 : 1 }}
            >
              {busy ? "Submitting..." : "Approve"}
            </button>
            <button
              onClick={() => decide("rejected")}
              disabled={busy}
              className="px-4 py-2 rounded-lg text-xs font-bold uppercase tracking-wider border transition-all"
              style={{ background: "#fef2f2", color: "#ef4444", borderColor: "#fca5a5",
                       fontFamily: "var(--font-heading)", opacity: busy ? 0.6 : 1 }}
            >
              Reject
            </button>
          </>
        )}

        {isVendor && (
          <>
            <button
              onClick={() => decide("online")}
              disabled={busy}
              className="px-4 py-2 rounded-lg text-xs font-bold uppercase tracking-wider border transition-all"
              style={{ background: "#eff6ff", color: "#3b82f6", borderColor: "#93c5fd",
                       fontFamily: "var(--font-heading)", opacity: busy ? 0.6 : 1 }}
            >
              Book Online
            </button>
            {agencies.map(a => (
              <button
                key={a.id}
                onClick={() => decide(a.id)}
                disabled={busy}
                className="px-4 py-2 rounded-lg text-xs font-bold uppercase tracking-wider transition-all"
                style={{ background: "var(--brand)", color: "#fff",
                         fontFamily: "var(--font-heading)", opacity: busy ? 0.6 : 1 }}
              >
                Book via {a.name}
              </button>
            ))}
            <button
              onClick={() => decide("rejected")}
              disabled={busy}
              className="px-4 py-2 rounded-lg text-xs font-bold uppercase tracking-wider border transition-all"
              style={{ background: "#fef2f2", color: "#ef4444", borderColor: "#fca5a5",
                       fontFamily: "var(--font-heading)", opacity: busy ? 0.6 : 1 }}
            >
              Reject Request
            </button>
          </>
        )}
      </div>
    </div>
  );
}

// ── Main Dashboard ─────────────────────────────────────────────────────────────

function AgentDashboardInner() {
  const router       = useRouter();
  const searchParams = useSearchParams();
  const focusId      = searchParams.get("approval");

  const [tab,         setTab]         = useState<"approvals" | "runs" | "register" | "horilla">("approvals");
  const [approvals,   setApprovals]   = useState<Approval[]>([]);
  const [runs,        setRuns]        = useState<Run[]>([]);
  const [register,    setRegister]    = useState<RegisterEntry[]>([]);
  const [agencies,    setAgencies]    = useState<{ id: string; name: string }[]>([]);
  const [horilla,     setHorilla]     = useState<HorillaRequest[]>([]);
  const [triggerBusy, setTriggerBusy] = useState<Record<number, boolean>>({});
  const [triggerDone, setTriggerDone] = useState<Record<number, boolean>>({});
  const [expanded,    setExpanded]    = useState<string | null>(focusId);
  const [loading,     setLoading]     = useState(true);
  const [authReady,   setAuthReady]   = useState(false);
  const [userName,    setUserName]    = useState<string | null>(null);

  // Auth guard
  useEffect(() => {
    if (!getToken()) { router.replace("/login"); return; }
    setUserName(getName());
    setAuthReady(true);
  }, [router]);

  // If a specific approval was linked to, switch to approvals tab
  useEffect(() => {
    if (focusId) { setTab("approvals"); setExpanded(focusId); }
  }, [focusId]);

  const load = useCallback(async () => {
    if (!authReady) return;
    try {
      const [appRes, runRes, regRes, agRes, horRes] = await Promise.all([
        apiFetch("/claude/agents/approvals"),
        apiFetch("/claude/agents/travel/runs?limit=30"),
        apiFetch("/claude/agents/travel/register?limit=20"),
        apiFetch("/claude/agents/travel/agencies"),
        apiFetch("/claude/agents/travel/horilla/pending"),
      ]);
      if (appRes.ok) { const d = await appRes.json(); setApprovals(d.approvals ?? []); }
      if (runRes.ok) { const d = await runRes.json(); setRuns(d.runs ?? []); }
      if (regRes.ok) { const d = await regRes.json(); setRegister(d.entries ?? []); }
      if (agRes.ok)  { const d = await agRes.json();  setAgencies(d.agencies ?? []); }
      if (horRes.ok) { const d = await horRes.json(); setHorilla(d.requests ?? []); }
    } catch {
      // network error — fail silently, will retry
    } finally {
      setLoading(false);
    }
  }, [authReady]);

  // Initial load
  useEffect(() => { load(); }, [load]);

  // Auto-refresh every 10 seconds
  useEffect(() => {
    const interval = setInterval(load, 10_000);
    return () => clearInterval(interval);
  }, [load]);

  async function handleDecide(approvalId: string, decision: string, note: string) {
    await apiFetch(`/claude/agents/approvals/${approvalId}/decide`, {
      method: "POST",
      body: JSON.stringify({ decision, reason: note, note }),
    });
    setTimeout(load, 1000);
  }

  async function handleTrigger(requestId: number) {
    setTriggerBusy(b => ({ ...b, [requestId]: true }));
    try {
      await apiFetch(`/claude/agents/travel/horilla/${requestId}/trigger`, { method: "POST" });
      setTriggerDone(d => ({ ...d, [requestId]: true }));
      // Refresh runs tab data so the new run shows up
      setTimeout(load, 1500);
    } finally {
      setTriggerBusy(b => ({ ...b, [requestId]: false }));
    }
  }

  const pendingApprovals = approvals.filter(a => a.decision === "pending");
  const activeRuns       = runs.filter(r => r.status === "running" || r.status === "waiting_for_human");

  if (!authReady) return null;

  return (
    <div className="min-h-screen" style={{ background: "var(--bg-primary)" }}>

      {/* Header */}
      <header className="bg-white border-b-2 border-gray-200 px-8 py-4 flex items-center justify-between">
        <div>
          <p className="text-xs uppercase tracking-[0.3em]"
             style={{ fontFamily: "var(--font-heading)", color: "var(--text-muted)" }}>
            LOF Internal
          </p>
          <h1 className="text-xl font-bold uppercase tracking-widest"
              style={{ fontFamily: "var(--font-heading)", color: "var(--brand)" }}>
            Agent Dashboard
          </h1>
        </div>
        <div className="flex items-center gap-3">
          <div className="text-right hidden sm:block">
            <p className="text-sm font-semibold"
               style={{ fontFamily: "var(--font-body)", color: "var(--text-primary)" }}>
              {userName || "User"}
            </p>
            <p className="text-xs uppercase tracking-wider"
               style={{ fontFamily: "var(--font-heading)", color: "var(--text-muted)", fontSize: "0.65rem" }}>
              {getRole()}
            </p>
          </div>
          <a href="/dashboard"
             className="btn"
             style={{ fontFamily: "var(--font-heading)", fontSize: "0.65rem",
                      padding: "0.5rem 1rem", border: "2px solid var(--border)",
                      color: "var(--text-secondary)" }}>
            Back to Apps
          </a>
          <button
            onClick={() => { logout(); router.replace("/login"); }}
            className="btn"
            style={{ fontFamily: "var(--font-heading)", fontSize: "0.65rem",
                     padding: "0.5rem 1rem", border: "2px solid var(--border)",
                     color: "var(--text-muted)" }}>
            Sign Out
          </button>
        </div>
      </header>

      <main className="max-w-6xl mx-auto px-6 py-8 space-y-6">

        {/* Stats bar */}
        <div className="grid grid-cols-2 sm:grid-cols-4 gap-4">
          {[
            { label: "Pending Approvals", value: pendingApprovals.length,
              color: pendingApprovals.length > 0 ? "#d97706" : "var(--brand)" },
            { label: "Active Runs",        value: activeRuns.length,       color: "#3b82f6" },
            { label: "Horilla Pending",    value: horilla.length,
              color: horilla.length > 0 ? "#ef4444" : "var(--brand)" },
            { label: "Bookings Made",      value: register.length,         color: "#059669" },
          ].map(s => (
            <div key={s.label} className="card p-5">
              <div className="text-3xl font-bold" style={{ color: s.color, fontFamily: "var(--font-heading)" }}>
                {loading ? "—" : s.value}
              </div>
              <div className="text-xs uppercase tracking-wider mt-1"
                   style={{ fontFamily: "var(--font-heading)", color: "var(--text-muted)" }}>
                {s.label}
              </div>
            </div>
          ))}
        </div>

        {/* Tabs */}
        <div className="flex gap-1 border-b flex-wrap" style={{ borderColor: "var(--border)" }}>
          {(["approvals", "runs", "horilla", "register"] as const).map(t => (
            <button
              key={t}
              onClick={() => setTab(t)}
              className="px-5 py-3 text-xs font-bold uppercase tracking-wider transition-all relative"
              style={{
                fontFamily: "var(--font-heading)",
                color: tab === t ? "var(--brand)" : "var(--text-muted)",
                borderBottom: tab === t ? "2px solid var(--brand)" : "2px solid transparent",
                marginBottom: "-1px",
              }}
            >
              {t === "approvals" ? `Approvals${pendingApprovals.length ? ` (${pendingApprovals.length})` : ""}` :
               t === "runs"      ? "Active Runs" :
               t === "horilla"   ? `Horilla Pending${horilla.length ? ` (${horilla.length})` : ""}` :
               "Travel Register"}
            </button>
          ))}
        </div>

        {/* Tab: Approvals */}
        {tab === "approvals" && (
          <div className="space-y-4">
            {loading ? (
              <div className="card p-8 text-center" style={{ color: "var(--text-muted)", fontFamily: "var(--font-body)" }}>
                Loading approvals...
              </div>
            ) : pendingApprovals.length === 0 ? (
              <div className="card p-10 text-center">
                <div className="text-4xl mb-3">✓</div>
                <p className="font-semibold" style={{ fontFamily: "var(--font-heading)", color: "var(--brand)" }}>
                  No Pending Approvals
                </p>
                <p className="text-sm mt-1" style={{ fontFamily: "var(--font-body)", color: "var(--text-muted)" }}>
                  All travel requests are up to date.
                </p>
              </div>
            ) : (
              pendingApprovals.map(approval => (
                <div
                  key={approval.id}
                  className="card overflow-hidden"
                  style={{
                    border: expanded === approval.id || approval.id === focusId
                      ? "2px solid var(--brand)"
                      : "2px solid var(--border)",
                  }}
                >
                  {/* Header row */}
                  <div
                    className="flex items-center justify-between p-5 cursor-pointer"
                    onClick={() => setExpanded(expanded === approval.id ? null : approval.id)}
                  >
                    <div className="flex items-center gap-3">
                      <div
                        className="w-10 h-10 rounded-xl flex items-center justify-center text-xl"
                        style={{ background: "var(--brand-bg)", color: "var(--brand)" }}
                      >
                        {approval.approval_type === "vendor_selection" ? "✈" :
                         approval.approval_type === "budget_override_hr" ? "💰" : "🔐"}
                      </div>
                      <div>
                        <div className="font-bold text-sm"
                             style={{ fontFamily: "var(--font-heading)", color: "var(--text-primary)" }}>
                          {approvalLabel(approval.approval_type)}
                        </div>
                        <div className="text-xs mt-0.5"
                             style={{ fontFamily: "var(--font-body)", color: "var(--text-muted)" }}>
                          Run: <code style={{ fontFamily: "var(--font-code)", fontSize: "0.7rem" }}>
                            {approval.run_id.slice(0, 8)}...
                          </code>
                          {" · "}Requested {fmt(approval.requested_at)}
                        </div>
                      </div>
                    </div>
                    <div className="flex items-center gap-3">
                      {approval.deadline && (
                        <div className="text-xs hidden sm:block"
                             style={{ fontFamily: "var(--font-body)", color: "#d97706" }}>
                          Due: {fmt(approval.deadline)}
                        </div>
                      )}
                      <span
                        className="px-3 py-1 rounded-full text-xs font-bold uppercase border"
                        style={{ background: "#fef3c7", color: "#d97706", borderColor: "#fcd34d",
                                 fontFamily: "var(--font-heading)", fontSize: "0.6rem" }}
                      >
                        Action Required
                      </span>
                      <svg
                        className="w-4 h-4 transition-transform"
                        style={{ transform: expanded === approval.id ? "rotate(180deg)" : "rotate(0deg)",
                                 color: "var(--text-muted)" }}
                        fill="none" stroke="currentColor" strokeWidth={2.5} viewBox="0 0 24 24"
                      >
                        <path strokeLinecap="round" strokeLinejoin="round" d="M19 9l-7 7-7-7" />
                      </svg>
                    </div>
                  </div>

                  {/* Expanded decision panel */}
                  {expanded === approval.id && (
                    <div className="px-5 pb-5">
                      <DecisionPanel
                        approval={approval}
                        agencies={agencies}
                        onDecide={handleDecide}
                      />
                    </div>
                  )}
                </div>
              ))
            )}

            {/* Decided approvals (collapsed) */}
            {approvals.filter(a => a.decision !== "pending").length > 0 && (
              <details className="mt-4">
                <summary
                  className="cursor-pointer text-xs uppercase tracking-wider py-2"
                  style={{ fontFamily: "var(--font-heading)", color: "var(--text-muted)" }}
                >
                  Decided ({approvals.filter(a => a.decision !== "pending").length})
                </summary>
                <div className="space-y-2 mt-2">
                  {approvals.filter(a => a.decision !== "pending").map(a => (
                    <div key={a.id} className="card p-4 flex items-center justify-between opacity-70">
                      <div>
                        <span className="text-xs font-bold" style={{ fontFamily: "var(--font-heading)",
                               color: "var(--text-primary)" }}>
                          {approvalLabel(a.approval_type)}
                        </span>
                        <span className="text-xs ml-3"
                              style={{ fontFamily: "var(--font-body)", color: "var(--text-muted)" }}>
                          {fmt(a.requested_at)}
                        </span>
                      </div>
                      <span className={`px-2 py-0.5 rounded-full text-xs font-bold uppercase border`}
                            style={{
                              background: a.decision === "approved" ? "#ecfdf5" :
                                          a.decision === "rejected"  ? "#fef2f2" : "#eff6ff",
                              color:      a.decision === "approved" ? "#059669" :
                                          a.decision === "rejected"  ? "#ef4444" : "#3b82f6",
                              borderColor: a.decision === "approved" ? "#a7f3d0" :
                                           a.decision === "rejected"  ? "#fca5a5" : "#93c5fd",
                              fontFamily: "var(--font-heading)", fontSize: "0.6rem",
                            }}>
                        {a.decision}
                      </span>
                    </div>
                  ))}
                </div>
              </details>
            )}
          </div>
        )}

        {/* Tab: Active Runs */}
        {tab === "runs" && (
          <div className="space-y-3">
            {loading ? (
              <div className="card p-8 text-center" style={{ color: "var(--text-muted)", fontFamily: "var(--font-body)" }}>
                Loading runs...
              </div>
            ) : runs.length === 0 ? (
              <div className="card p-10 text-center">
                <p style={{ fontFamily: "var(--font-body)", color: "var(--text-muted)" }}>
                  No travel agent runs yet.
                </p>
              </div>
            ) : (
              runs.map(run => (
                <div key={run.run_id} className="card p-5">
                  <div className="flex items-start justify-between gap-4">
                    <div className="min-w-0 flex-1">
                      <div className="flex items-center gap-2 flex-wrap">
                        {statusChip(run.status)}
                        <code className="text-xs" style={{ fontFamily: "var(--font-code)",
                               color: "var(--text-muted)", fontSize: "0.7rem" }}>
                          {run.run_id.slice(0, 12)}...
                        </code>
                      </div>
                      <div className="mt-2">
                        <span className="font-semibold text-sm"
                              style={{ fontFamily: "var(--font-body)", color: "var(--text-primary)" }}>
                          {run.metadata?.employee_name ?? "Employee"}
                        </span>
                        {run.metadata?.travel_from && run.metadata?.travel_to && (
                          <span className="ml-2 text-sm"
                                style={{ fontFamily: "var(--font-body)", color: "var(--text-secondary)" }}>
                            {run.metadata.travel_from} → {run.metadata.travel_to}
                          </span>
                        )}
                        {run.metadata?.departure_date && (
                          <span className="ml-2 text-xs"
                                style={{ fontFamily: "var(--font-body)", color: "var(--text-muted)" }}>
                            · {String(run.metadata.departure_date)}
                          </span>
                        )}
                      </div>
                      <div className="flex gap-4 mt-1 flex-wrap">
                        {run.metadata?.travel_class && (
                          <span className="text-xs capitalize"
                                style={{ fontFamily: "var(--font-body)", color: "var(--text-muted)" }}>
                            {String(run.metadata.travel_type)} · {String(run.metadata.travel_class)}
                          </span>
                        )}
                        <span className="text-xs" style={{ fontFamily: "var(--font-body)", color: "var(--text-muted)" }}>
                          Started: {fmt(run.created_at)}
                        </span>
                        {run.completed_at && (
                          <span className="text-xs" style={{ fontFamily: "var(--font-body)", color: "var(--text-muted)" }}>
                            Completed: {fmt(run.completed_at)}
                          </span>
                        )}
                      </div>
                    </div>
                    <div className="flex flex-col items-end gap-2">
                      {run.pending_approvals > 0 && (
                        <span
                          className="px-2 py-0.5 rounded-full text-xs font-bold"
                          style={{ background: "#fef3c7", color: "#d97706",
                                   fontFamily: "var(--font-heading)", fontSize: "0.6rem" }}
                        >
                          {run.pending_approvals} pending
                        </span>
                      )}
                    </div>
                  </div>
                </div>
              ))
            )}
          </div>
        )}

        {/* Tab: Horilla Pending Requests */}
        {tab === "horilla" && (
          <div className="space-y-4">
            <div className="flex items-center justify-between">
              <p className="text-xs" style={{ fontFamily: "var(--font-body)", color: "var(--text-muted)" }}>
                Travel requests approved in Horilla HR but not yet handed to the agent.
                Click <strong>Trigger Agent</strong> to start processing immediately.
              </p>
              <button
                onClick={load}
                className="text-xs px-3 py-1.5 rounded border transition-all"
                style={{ fontFamily: "var(--font-heading)", color: "var(--brand)",
                         borderColor: "var(--brand-border)", background: "var(--brand-bg)" }}
              >
                ↻ Refresh
              </button>
            </div>

            {loading ? (
              <div className="card p-8 text-center" style={{ color: "var(--text-muted)", fontFamily: "var(--font-body)" }}>
                Loading Horilla requests...
              </div>
            ) : horilla.length === 0 ? (
              <div className="card p-10 text-center">
                <div className="text-4xl mb-3">✓</div>
                <p className="font-semibold" style={{ fontFamily: "var(--font-heading)", color: "var(--brand)" }}>
                  No Pending Horilla Requests
                </p>
                <p className="text-sm mt-1" style={{ fontFamily: "var(--font-body)", color: "var(--text-muted)" }}>
                  All approved travel requests have been picked up by the agent.
                </p>
              </div>
            ) : (
              horilla.map(req => {
                const done = triggerDone[req.id];
                const busy = triggerBusy[req.id];
                return (
                  <div
                    key={req.id}
                    className="card p-5"
                    style={{ border: done ? "2px solid #a7f3d0" : "2px solid var(--border)",
                             opacity: done ? 0.75 : 1 }}
                  >
                    <div className="flex items-start justify-between gap-4 flex-wrap">
                      <div className="flex-1 min-w-0">
                        {/* Route + employee */}
                        <div className="flex items-center gap-2 flex-wrap">
                          <span
                            className="px-2 py-0.5 rounded-full text-xs font-bold uppercase border"
                            style={{ background: "#fef3c7", color: "#d97706", borderColor: "#fcd34d",
                                     fontFamily: "var(--font-heading)", fontSize: "0.6rem" }}
                          >
                            Awaiting Agent
                          </span>
                          <span className="text-xs"
                                style={{ fontFamily: "var(--font-body)", color: "var(--text-muted)" }}>
                            Horilla ID #{req.id}
                          </span>
                        </div>

                        <div className="mt-2">
                          <span className="font-bold text-sm"
                                style={{ fontFamily: "var(--font-heading)", color: "var(--text-primary)" }}>
                            {req.employee_name}
                          </span>
                          {req.department && (
                            <span className="ml-2 text-xs"
                                  style={{ fontFamily: "var(--font-body)", color: "var(--text-muted)" }}>
                              — {req.department}
                            </span>
                          )}
                        </div>

                        <div className="flex items-center gap-1 mt-1">
                          <span className="text-sm font-semibold"
                                style={{ fontFamily: "var(--font-body)", color: "var(--brand)" }}>
                            {req.travel_from}
                          </span>
                          <span style={{ color: "var(--text-muted)" }}>→</span>
                          <span className="text-sm font-semibold"
                                style={{ fontFamily: "var(--font-body)", color: "var(--brand)" }}>
                            {req.travel_to}
                          </span>
                        </div>

                        <div className="flex flex-wrap gap-4 mt-2 text-xs"
                             style={{ fontFamily: "var(--font-body)", color: "var(--text-muted)" }}>
                          <span>✈ {req.departure_date} → {req.return_date}</span>
                          <span className="capitalize">{req.travel_type} · {req.travel_class}</span>
                          {req.estimated_cost > 0 && (
                            <span style={{ color: "var(--text-secondary)" }}>
                              Est. ₹{Number(req.estimated_cost).toLocaleString("en-IN")}
                            </span>
                          )}
                          {req.purpose && (
                            <span className="truncate max-w-xs" title={req.purpose}>
                              Purpose: {req.purpose}
                            </span>
                          )}
                        </div>
                      </div>

                      {/* Trigger button */}
                      <div className="flex-shrink-0">
                        {done ? (
                          <div
                            className="px-4 py-2 rounded-lg text-xs font-bold uppercase tracking-wider"
                            style={{ background: "#ecfdf5", color: "#059669",
                                     fontFamily: "var(--font-heading)", border: "2px solid #a7f3d0" }}
                          >
                            ✓ Agent Triggered
                          </div>
                        ) : (
                          <button
                            onClick={() => handleTrigger(req.id)}
                            disabled={busy}
                            className="px-4 py-2 rounded-lg text-xs font-bold uppercase tracking-wider transition-all"
                            style={{
                              background: busy ? "var(--brand-bg)" : "var(--brand)",
                              color: busy ? "var(--brand)" : "#fff",
                              border: busy ? "2px solid var(--brand-border)" : "2px solid var(--brand)",
                              fontFamily: "var(--font-heading)",
                              cursor: busy ? "wait" : "pointer",
                            }}
                          >
                            {busy ? "Triggering…" : "▶ Trigger Agent"}
                          </button>
                        )}
                      </div>
                    </div>
                  </div>
                );
              })
            )}
          </div>
        )}

        {/* Tab: Travel Register */}
        {tab === "register" && (
          <div>
            {loading ? (
              <div className="card p-8 text-center" style={{ color: "var(--text-muted)", fontFamily: "var(--font-body)" }}>
                Loading register...
              </div>
            ) : register.length === 0 ? (
              <div className="card p-10 text-center">
                <p style={{ fontFamily: "var(--font-body)", color: "var(--text-muted)" }}>
                  No confirmed bookings yet.
                </p>
              </div>
            ) : (
              <div className="card overflow-hidden">
                <div className="overflow-x-auto">
                  <table className="w-full text-sm">
                    <thead>
                      <tr style={{ background: "#003366" }}>
                        {["Employee", "Route", "Type", "Class", "Departure", "Booked Via", "Cost", "Status"].map(h => (
                          <th key={h} className="px-4 py-3 text-left text-xs font-bold uppercase tracking-wider"
                              style={{ fontFamily: "var(--font-heading)", color: "#fff", whiteSpace: "nowrap" }}>
                            {h}
                          </th>
                        ))}
                      </tr>
                    </thead>
                    <tbody>
                      {register.map((e, i) => (
                        <tr
                          key={e.id}
                          style={{ background: i % 2 === 0 ? "var(--bg-primary)" : "var(--bg-secondary)" }}
                        >
                          <td className="px-4 py-3" style={{ fontFamily: "var(--font-body)", color: "var(--text-primary)" }}>
                            <div className="font-semibold">{e.employee_name}</div>
                            <div className="text-xs" style={{ color: "var(--text-muted)" }}>{e.department}</div>
                          </td>
                          <td className="px-4 py-3 text-xs"
                              style={{ fontFamily: "var(--font-body)", color: "var(--text-secondary)", whiteSpace: "nowrap" }}>
                            {e.route}
                          </td>
                          <td className="px-4 py-3 text-xs capitalize"
                              style={{ fontFamily: "var(--font-body)", color: "var(--text-secondary)" }}>
                            {e.travel_type}
                          </td>
                          <td className="px-4 py-3 text-xs"
                              style={{ fontFamily: "var(--font-body)", color: "var(--text-secondary)", whiteSpace: "nowrap" }}>
                            {fmtDate(e.departure_date)}
                          </td>
                          <td className="px-4 py-3 text-xs"
                              style={{ fontFamily: "var(--font-body)", color: "var(--text-secondary)", whiteSpace: "nowrap" }}>
                            {fmtDate(e.departure_date)}
                          </td>
                          <td className="px-4 py-3 text-xs"
                              style={{ fontFamily: "var(--font-body)", color: "var(--text-secondary)" }}>
                            {e.booked_via === "agency" ? (e.agency_name ?? "Agency") : "Online"}
                          </td>
                          <td className="px-4 py-3 text-xs font-bold"
                              style={{ fontFamily: "var(--font-heading)", color: "var(--brand)", whiteSpace: "nowrap" }}>
                            ₹{Number(e.total_cost).toLocaleString("en-IN")}
                          </td>
                          <td className="px-4 py-3">
                            <span className="px-2 py-0.5 rounded-full text-xs font-bold uppercase border"
                                  style={{ background: "#ecfdf5", color: "#059669", borderColor: "#a7f3d0",
                                           fontFamily: "var(--font-heading)", fontSize: "0.6rem" }}>
                              {e.status}
                            </span>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            )}
          </div>
        )}

        {/* Auto-refresh indicator */}
        <div className="text-center text-xs" style={{ fontFamily: "var(--font-body)", color: "var(--text-muted)" }}>
          Auto-refreshes every 10 seconds · Last update: {new Date().toLocaleTimeString("en-IN")}
        </div>
      </main>
    </div>
  );
}

export default function AgentDashboard() {
  return (
    <Suspense>
      <AgentDashboardInner />
    </Suspense>
  );
}
