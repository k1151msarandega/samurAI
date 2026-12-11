/** "Sphingolipid & glycolipid degradation block — PSAP, GBA1, GLB1" -> "Sphingolipid & glycolipid degradation block" */
export const shortLabel = (s: string) => s.split(" — ")[0];

export const titleCase = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);

export function useTheme() {
  const read = () => {
    const a = document.documentElement.getAttribute("data-theme");
    if (a === "dark" || a === "light") return a;
    return window.matchMedia?.("(prefers-color-scheme: dark)").matches ? "dark" : "light";
  };
  return { read, set: (t: "light" | "dark") => { document.documentElement.setAttribute("data-theme", t); try { localStorage.setItem("atlas.theme", t); } catch { /* storage can be blocked */ } } };
}
