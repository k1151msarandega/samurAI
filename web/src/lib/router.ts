import { useEffect, useState } from "react";

/** Tiny hash router, so the FastAPI host never needs to know about page URLs: #/disease/MONDO:0009265 */
export function parse(hash: string) {
  const raw = hash.replace(/^#/, "") || "/";
  const [p, q = ""] = raw.split("?");
  const parts = p.split("/").filter(Boolean).map((x) => decodeURIComponent(x));
  return { parts, query: new URLSearchParams(q), path: "/" + parts.join("/") };
}

export function useRoute() {
  const [h, setH] = useState(() => window.location.hash);
  useEffect(() => {
    const f = () => setH(window.location.hash);
    window.addEventListener("hashchange", f);
    return () => window.removeEventListener("hashchange", f);
  }, []);
  return parse(h);
}

export const href = (...parts: string[]) => "#/" + parts.map((x) => encodeURIComponent(x)).join("/");
export const go = (to: string) => { window.location.hash = to.startsWith("#") ? to : "#" + to; };
