import { useEffect, useState } from "react";

// eslint-disable-next-line @typescript-eslint/no-explicit-any
export type J = any;

const BASE = "/api";
const cache = new Map<string, Promise<J>>();

export function get(path: string, opts: { fresh?: boolean } = {}): Promise<J> {
  if (!opts.fresh && cache.has(path)) return cache.get(path)!;
  const p = fetch(BASE + path).then(async (r) => {
    if (!r.ok) {
      let msg = r.statusText;
      try { msg = (await r.json()).detail || msg; } catch { /* keep statusText */ }
      throw new Error(typeof msg === "string" ? msg : JSON.stringify(msg));
    }
    return r.json();
  });
  p.catch(() => cache.delete(path));
  cache.set(path, p);
  return p;
}

export async function post(path: string, body: unknown): Promise<J> {
  const r = await fetch(BASE + path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  if (!r.ok) {
    let msg = r.statusText;
    try { msg = (await r.json()).detail || msg; } catch { /* keep */ }
    throw new Error(typeof msg === "string" ? msg : JSON.stringify(msg));
  }
  return r.json();
}

export type Async<T> = { data: T | null; error: string | null; loading: boolean };

/** Fetch on mount / when `path` changes. Pass null to skip. */
export function useGet<T = J>(path: string | null): Async<T> {
  const [s, set] = useState<Async<T>>({ data: null, error: null, loading: !!path });
  useEffect(() => {
    if (!path) { set({ data: null, error: null, loading: false }); return; }
    let live = true;
    set((x) => ({ data: x.data, error: null, loading: true }));
    get(path).then(
      (d) => live && set({ data: d, error: null, loading: false }),
      (e) => live && set({ data: null, error: String(e.message || e), loading: false }),
    );
    return () => { live = false; };
  }, [path]);
  return s;
}

export const pct = (x: number) => Math.round(x * 100) + "%";
export const enc = encodeURIComponent;
