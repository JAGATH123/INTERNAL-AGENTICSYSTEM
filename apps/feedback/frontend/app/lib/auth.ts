/**
 * LOF Auth — Feedback App
 * ─────────────────────────
 * Authentication is provided by the LOF Internal Portal.
 * The portal passes a JWT via ?lof_token= URL param on first load.
 * This module stores and reads that token from localStorage.
 */

const TOKEN_KEY = 'lof_token';
const USER_KEY  = 'lof_user';

const PORTAL = process.env.NEXT_PUBLIC_PORTAL_URL ?? 'http://localhost:3001';

export interface LofUser {
  role:      string;
  username:  string;
  full_name: string | null;
}

export function getToken(): string | null {
  if (typeof window === 'undefined') return null;
  return localStorage.getItem(TOKEN_KEY);
}

export function getLofUser(): LofUser | null {
  if (typeof window === 'undefined') return null;
  try {
    const raw = localStorage.getItem(USER_KEY);
    return raw ? JSON.parse(raw) : null;
  } catch { return null; }
}

export function setAuth(token: string, user: LofUser) {
  localStorage.setItem(TOKEN_KEY, token);
  localStorage.setItem(USER_KEY, JSON.stringify(user));
}

export function clearAuth() {
  localStorage.removeItem(TOKEN_KEY);
  localStorage.removeItem(USER_KEY);
}

// Legacy shape used by existing admin page components
export interface AuthUser {
  token:     string;
  role:      string;
  username:  string;
  full_name: string | null;
}

export function getAuth(): AuthUser | null {
  const token = getToken();
  const user  = getLofUser();
  if (!token || !user) return null;
  return { token, ...user };
}

export function authHeaders(): HeadersInit {
  const token = getToken();
  return token ? { Authorization: `Bearer ${token}` } : {};
}

export async function apiFetch(path: string, init: RequestInit = {}): Promise<Response> {
  const res = await fetch(path, {
    ...init,
    headers: { ...authHeaders(), ...(init.headers ?? {}) },
  });
  if (res.status === 401) {
    clearAuth();
    window.location.href = PORTAL;
  }
  return res;
}
