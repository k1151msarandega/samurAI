import { useSyncExternalStore } from "react";

/** "Viewing as": the same graph, with the parts a given reader needs first. Roles follow the challenge brief's four users. */
export type Role = "leader" | "family" | "scout" | "researcher";
export type SecKey = "connections" | "leads" | "research" | "genes" | "features" | "groups" | "predicted" | "where" | "gaps";

export const ROLES: Record<Role, { label: string; blurb: string; focus: string; order: SecKey[] }> = {
  leader: {
    label: "Patient-group leader", blurb: "Building a registry or research effort. Needs an existing asset, a collaborator and a next step.",
    focus: "Leads and patient groups come first, then the diseases you could pool evidence with.",
    order: ["leads", "groups", "connections", "research", "features", "genes", "predicted", "where", "gaps"],
  },
  family: {
    label: "Newly diagnosed family", blurb: "Needs the right community, in plain words, and honesty when there isn't one.",
    focus: "Communities first, then what is not known yet and what evidence could change that.",
    order: ["groups", "leads", "gaps", "connections", "research", "features", "genes", "predicted", "where"],
  },
  scout: {
    label: "Therapeutics scout", blurb: "Holds a mechanism and needs the clusters it could treat, with assets and unmet need.",
    focus: "Genes and drugs first, then connected diseases, live trials and the communities around them.",
    order: ["genes", "connections", "research", "groups", "leads", "predicted", "features", "where", "gaps"],
  },
  researcher: {
    label: "Researcher", blurb: "Works on one gene or disease and wants colleagues and models in mechanistically similar ones.",
    focus: "Connected diseases and their shared features first, then genes, papers and trials.",
    order: ["connections", "features", "genes", "research", "leads", "predicted", "groups", "where", "gaps"],
  },
};
export const ROLE_KEYS = Object.keys(ROLES) as Role[];

let role: Role = "leader";
let chosen = false; // true only once the person has picked a role themselves (now or on an earlier visit)
try { const s = localStorage.getItem("atlas.role"); if (s && s in ROLES) { role = s as Role; chosen = true; } } catch { /* storage may be blocked */ }
const subs = new Set<() => void>();
export function setRole(r: Role) { role = r; chosen = true; try { localStorage.setItem("atlas.role", r); } catch { /* ignore */ } subs.forEach((f) => f()); }
export function useRole(): Role {
  return useSyncExternalStore((f) => { subs.add(f); return () => subs.delete(f); }, () => role);
}

/** The role to tell the assistant about: only what the person explicitly picked, never a default we assumed. */
export function chosenRole(): Role | null { return chosen ? role : null; }
