"use client";
import { useState, FormEvent } from "react";
import { useRouter } from "next/navigation";
import Image from "next/image";
import { login } from "../lib/auth";

export default function LoginPage() {
  const router = useRouter();
  const [username, setUsername]       = useState("");
  const [password, setPassword]       = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [error, setError]             = useState("");
  const [loading, setLoading]         = useState(false);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    setError(""); setLoading(true);
    try {
      await login(username, password);
      router.replace("/dashboard");
    } catch {
      setError("Invalid username or password.");
      setLoading(false);
    }
  }

  return (
    <div style={{ minHeight: "100vh", background: "var(--bg-primary)", display: "flex", alignItems: "center", justifyContent: "center", padding: "clamp(16px, 5vw, 40px) 0" }}>
      <div style={{ width: "100%", maxWidth: 420, padding: "0 clamp(16px, 5vw, 24px)" }}>

        {/* Logo */}
        <div style={{ textAlign: "center", marginBottom: "clamp(24px, 6vw, 40px)" }}>
          <div style={{ margin: "0 auto clamp(16px, 4vw, 24px)", width: "clamp(100px, 30vw, 160px)", display: "flex", alignItems: "center", justifyContent: "center" }}>
            <Image
              src="/lof_logo.png"
              alt="LOF Logo"
              width={160}
              height={80}
              priority
              style={{ width: "100%", height: "auto", objectFit: "contain" }}
            />
          </div>

          <div style={{ width: 40, height: 2, background: "var(--brand)", margin: "0 auto clamp(12px, 3vw, 18px)", borderRadius: 2 }} />

          <h1 style={{ fontFamily: "var(--font-heading)", fontSize: "clamp(16px, 4.5vw, 22px)", fontWeight: 900, color: "var(--text-heading)", letterSpacing: "0.1em", textTransform: "uppercase", marginBottom: 6 }}>
            LOF INTERNAL
          </h1>
          <p style={{ fontFamily: "var(--font-heading)", fontSize: "clamp(8px, 2vw, 10px)", letterSpacing: "0.3em", color: "var(--text-muted)", textTransform: "uppercase" }}>
            PLATFORM LOGIN
          </p>
        </div>

        {/* Card */}
        <div className="card" style={{ padding: "clamp(20px, 5vw, 32px)" }}>
          <form onSubmit={handleSubmit}>
            <div style={{ marginBottom: 14 }}>
              <label style={{ fontFamily: "var(--font-heading)", fontSize: 10, fontWeight: 700, letterSpacing: "0.2em", color: "var(--text-muted)", textTransform: "uppercase", display: "block", marginBottom: 6 }}>
                USERNAME
              </label>
              <input
                required autoFocus
                value={username}
                onChange={e => setUsername(e.target.value)}
                placeholder="Enter username"
                className="input"
              />
            </div>

            <div style={{ marginBottom: 20 }}>
              <label style={{ fontFamily: "var(--font-heading)", fontSize: 10, fontWeight: 700, letterSpacing: "0.2em", color: "var(--text-muted)", textTransform: "uppercase", display: "block", marginBottom: 6 }}>
                PASSWORD
              </label>
              <div style={{ position: "relative" }}>
                <input
                  required
                  type={showPassword ? "text" : "password"}
                  value={password}
                  onChange={e => setPassword(e.target.value)}
                  placeholder="Enter password"
                  className="input"
                  style={{ paddingRight: 44 }}
                />
                <button
                  type="button"
                  onClick={() => setShowPassword(v => !v)}
                  style={{ position: "absolute", right: 12, top: "50%", transform: "translateY(-50%)", background: "none", border: "none", cursor: "pointer", color: "var(--text-muted)", padding: 0, display: "flex", alignItems: "center" }}
                  tabIndex={-1}
                >
                  {showPassword ? (
                    <svg width="18" height="18" fill="none" stroke="currentColor" strokeWidth="2" viewBox="0 0 24 24">
                      <path strokeLinecap="round" strokeLinejoin="round" d="M3 3l18 18M10.477 10.477A3 3 0 0013.5 13.5M6.228 6.228A10.45 10.45 0 003 12c1.657 4.418 6.08 7.5 9 7.5a9.9 9.9 0 004.772-1.228M9.75 9.75A3 3 0 0114.25 14.25M17.772 17.772C16.343 18.86 14.736 19.5 12 19.5c-2.92 0-7.343-3.082-9-7.5 1.03-2.747 3.05-4.963 5.228-6.272" />
                    </svg>
                  ) : (
                    <svg width="18" height="18" fill="none" stroke="currentColor" strokeWidth="2" viewBox="0 0 24 24">
                      <path strokeLinecap="round" strokeLinejoin="round" d="M2.036 12.322a1.012 1.012 0 010-.639C3.423 7.51 7.36 4.5 12 4.5c4.638 0 8.573 3.007 9.963 7.178.07.207.07.431 0 .639C20.577 16.49 16.64 19.5 12 19.5c-4.638 0-8.573-3.007-9.963-7.178z" /><circle cx="12" cy="12" r="3" />
                    </svg>
                  )}
                </button>
              </div>
            </div>

            {error && (
              <div style={{ background: "var(--red-bg)", border: "1px solid var(--red-border)", borderRadius: "var(--radius-md)", padding: "10px 14px", marginBottom: 16, fontFamily: "var(--font-body)", fontSize: 14, color: "var(--red)" }}>
                {error}
              </div>
            )}

            <button
              type="submit"
              className="btn btn-primary"
              style={{ width: "100%", padding: "13px", fontSize: 13 }}
              disabled={loading}
            >
              {loading ? "SIGNING IN…" : "SIGN IN →"}
            </button>
          </form>
        </div>

      </div>
    </div>
  );
}
