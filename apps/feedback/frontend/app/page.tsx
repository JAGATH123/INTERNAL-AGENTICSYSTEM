"use client";

import { useEffect, Suspense } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { getToken, getLofUser, setAuth } from "./lib/auth";

const PORTAL = process.env.NEXT_PUBLIC_PORTAL_URL ?? "http://localhost:3001";

function Redirector() {
  const router = useRouter();
  const params = useSearchParams();

  useEffect(() => {
    // Capture token handoff from LOF Portal (needed in dev — different origins)
    const token    = params.get("lof_token");
    const role     = params.get("lof_role") ?? "trainer";
    const username = params.get("lof_username") ?? "";
    const fullName = params.get("lof_name") ?? null;

    if (token) {
      // Prefer URL params; fall back to cached user info (when navigating from another app).
      const cached = getLofUser();
      const resolvedUsername = username || cached?.username || "";
      const resolvedRole     = role     || cached?.role     || "trainer";
      const resolvedName     = fullName ?? cached?.full_name ?? null;
      if (resolvedUsername) {
        setAuth(token, { role: resolvedRole, username: resolvedUsername, full_name: resolvedName });
      } else {
        // No user info at all — at minimum store the token so getToken() passes.
        localStorage.setItem("lof_token", token);
      }
      // Clean the URL
      const clean = new URL(window.location.href);
      ["lof_token", "lof_role", "lof_username", "lof_name"].forEach(k => clean.searchParams.delete(k));
      window.history.replaceState({}, "", clean.pathname + (clean.search || ""));
    }

    if (!getToken()) {
      window.location.href = PORTAL;
      return;
    }
    router.replace("/admin");
  }, [router, params]);

  return (
    <div style={{ minHeight: "100vh", display: "flex", alignItems: "center", justifyContent: "center" }}>
      <p style={{ fontFamily: "var(--font-body)", color: "var(--text-muted)" }}>Loading…</p>
    </div>
  );
}

export default function Root() {
  return (
    <Suspense>
      <Redirector />
    </Suspense>
  );
}
