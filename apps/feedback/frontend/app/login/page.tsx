"use client";

import { useEffect } from "react";

const PORTAL = process.env.NEXT_PUBLIC_PORTAL_URL ?? "http://localhost:3001";

/**
 * This app has no separate login.
 * Authentication is handled by the LOF Internal Portal.
 */
export default function LoginPage() {
  useEffect(() => {
    window.location.href = PORTAL;
  }, []);

  return (
    <div style={{ minHeight: "100vh", display: "flex", alignItems: "center", justifyContent: "center" }}>
      <p style={{ fontFamily: "var(--font-body)", color: "var(--text-muted)" }}>
        Redirecting to LOF Portal…
      </p>
    </div>
  );
}
