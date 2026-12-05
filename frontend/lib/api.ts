export const DEMO_USERS = [
  { id: "usr_nino", name: "ნინო ციკლაძე", role: "მფლობელი", canApprove: true },
  { id: "usr_giorgi", name: "გიორგი ციკლაძე", role: "უფროსი", canApprove: true },
  { id: "usr_mariam", name: "მარიამ ციკლაძე", role: "მოზარდი", canApprove: false },
  { id: "usr_luka", name: "ლუკა ციკლაძე", role: "ბავშვი", canApprove: false },
];

const USER_KEY = "family-ai-user";

export function getUserId(): string {
  if (typeof window === "undefined") return "usr_nino";
  return window.localStorage.getItem(USER_KEY) || "usr_nino";
}

export function setUserId(id: string): void {
  window.localStorage.setItem(USER_KEY, id);
  window.dispatchEvent(new Event("family-ai-user-changed"));
}

export class ApiError extends Error {
  status: number;
  code: string;
  constructor(status: number, code: string, message: string) {
    super(message);
    this.status = status;
    this.code = code;
  }
}

export async function api<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers);
  headers.set("X-User-Id", getUserId());
  if (init.body && !headers.has("Content-Type")) headers.set("Content-Type", "application/json");
  const response = await fetch(`/api${path}`, { ...init, headers, cache: "no-store" });
  const text = await response.text();
  let data: unknown = null;
  if (text) {
    try {
      data = JSON.parse(text);
    } catch {
      data = { detail: text };
    }
  }
  if (!response.ok) {
    const detail = (data as { detail?: unknown })?.detail;
    let code = `http_${response.status}`;
    let message = `მოთხოვნა ვერ შესრულდა (HTTP ${response.status}).`;
    if (typeof detail === "string") message = detail;
    else if (detail && typeof detail === "object") {
      const d = detail as Record<string, unknown>;
      code = String(d.code || code);
      message = String(d.message_ka || d.message || message);
    }
    throw new ApiError(response.status, code, message);
  }
  return data as T;
}

export function money(value: number | string | null | undefined): string {
  const n = typeof value === "string" ? Number(value) : value ?? 0;
  return `${Number.isFinite(n) ? n.toFixed(2) : "0.00"} ₾`;
}

export function dateKa(value: string | null | undefined): string {
  if (!value) return "—";
  const d = new Date(value);
  if (Number.isNaN(d.getTime())) return value;
  return d.toLocaleString("ka-GE", { dateStyle: "medium", timeStyle: "short" });
}

export function shortId(id: string | null | undefined): string {
  return id ? id.replace(/^([a-z]+)_/, "$1_…").slice(0, 14) : "—";
}
