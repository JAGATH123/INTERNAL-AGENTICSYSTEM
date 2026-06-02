export interface AuthUser {
  token: string;
  role: string;
  username: string;
  full_name: string | null;
  company_id:   string | null;
  company_slug: string | null;
}

const KEY = "lof_auth";

export function getAuth(): AuthUser | null {
  if (typeof window === "undefined") return null;
  try {
    const raw = localStorage.getItem(KEY);
    return raw ? JSON.parse(raw) : null;
  } catch { return null; }
}

export function setAuth(data: AuthUser) {
  localStorage.setItem(KEY, JSON.stringify(data));
}

export function clearAuth() {
  localStorage.removeItem(KEY);
}

export function getToken()      { return getAuth()?.token        ?? null; }
export function getRole()       { return getAuth()?.role          ?? null; }
export function getName()       { return getAuth()?.full_name      ?? null; }
export function getUsername()   { return getAuth()?.username       ?? null; }
export function getCompanyId()  { return getAuth()?.company_id     ?? null; }
export function getCompanySlug(){ return getAuth()?.company_slug   ?? null; }

export async function login(username: string, password: string) {
  const API = process.env.NEXT_PUBLIC_API_URL ?? "";
  const res = await fetch(`${API}/auth/login`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ username, password }),
  });
  if (!res.ok) throw new Error("Invalid credentials");
  const data = await res.json();
  setAuth({
    token:        data.access_token,
    role:         data.role,
    username:     data.username,
    full_name:    data.full_name    ?? null,
    company_id:   data.company_id   ?? null,
    company_slug: data.company_slug ?? null,
  });
  return data;
}

export function logout() {
  clearAuth();
}

export async function apiFetch(path: string, opts: RequestInit = {}) {
  const token = getToken();
  const API   = process.env.NEXT_PUBLIC_API_URL ?? "";
  const res   = await fetch(`${API}${path}`, {
    ...opts,
    headers: {
      "Content-Type": "application/json",
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
      ...(opts.headers ?? {}),
    },
  });
  if (res.status === 401) {
    clearAuth();
    window.location.href = "/login";
    throw new Error("Unauthorized");
  }
  return res;
}
