export class ApiError extends Error {
  constructor(public status: number, public detail: string) {
    super(detail);
  }
}

const KEY = "kibo.token";

/** Token from ?t= (moved to sessionStorage and hidden from the URL) or from a previous load. */
export function getToken(): string {
  const url = new URL(location.href);
  const t = url.searchParams.get("t");
  if (t) {
    sessionStorage.setItem(KEY, t);
    url.searchParams.delete("t");
    history.replaceState(null, "", url.pathname + url.search + url.hash);
  }
  return sessionStorage.getItem(KEY) ?? "";
}

export async function api<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers);
  headers.set("Authorization", `Bearer ${getToken()}`);
  if (typeof init.body === "string" && !headers.has("Content-Type")) headers.set("Content-Type", "application/json");
  const res = await fetch(path, { ...init, headers });
  if (!res.ok) {
    const body = await res.json().catch(() => null);
    const d = body?.detail;
    throw new ApiError(res.status, typeof d === "string" ? d : res.statusText || `Error ${res.status}`);
  }
  return (res.status === 204 ? undefined : res.json()) as Promise<T>; // 204 (DELETE) has no body
}

/** Authenticated binary GET (e.g. photo thumbnails): the token stays in the header, never in a URL or the DOM. */
export async function apiBlob(path: string): Promise<Blob> {
  const res = await fetch(path, { headers: { Authorization: `Bearer ${getToken()}` } });
  if (!res.ok) throw new ApiError(res.status, res.statusText || `Error ${res.status}`);
  return res.blob();
}
