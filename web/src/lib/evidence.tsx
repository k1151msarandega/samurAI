import { pct } from "./api";

export type EvKey = "observed" | "curated" | "electronic" | "inferred" | "text_matched" | "extracted" | "predicted";

/** Each evidence type has a colour AND a line pattern, so it never relies on colour alone. */
export const EVIDENCE: Record<EvKey, { label: string; hint: string; dash: string; tier: "evidence" | "hypothesis" }> = {
  observed: { label: "Observed", hint: "Seen in clinical or lab data.", dash: "", tier: "evidence" },
  curated: { label: "Curated", hint: "From expert-curated knowledge.", dash: "", tier: "evidence" },
  electronic: { label: "Computer-annotated", hint: "Automatic annotation, not hand-checked.", dash: "7 3", tier: "evidence" },
  inferred: { label: "Inferred", hint: "Worked out by the atlas from shared features. A hypothesis.", dash: "5 4", tier: "hypothesis" },
  text_matched: { label: "Keyword match", hint: "Found by keyword search, not confirmed.", dash: "1.5 3.5", tier: "hypothesis" },
  extracted: { label: "AI-extracted", hint: "Read from a paper by AI and not checked by a person.", dash: "8 3 2 3", tier: "hypothesis" },
  predicted: { label: "Predicted (GNN)", hint: "A graph neural network's guess. Not evidence.", dash: "2 4", tier: "hypothesis" },
};

export const ev = (t: string) => EVIDENCE[t as EvKey] ?? { label: t, hint: "", dash: "", tier: "hypothesis" as const };
export const evColor = (t: string) => `var(--ev-${t in EVIDENCE ? t : "text_matched"})`;

export function LineSample({ type, w = 24 }: { type: string; w?: number }) {
  return (
    <svg width={w} height="8" viewBox={`0 0 ${w} 8`} aria-hidden="true">
      <line x1="1" y1="4" x2={w - 1} y2="4" stroke={evColor(type)} strokeWidth="2.5" strokeDasharray={ev(type).dash} strokeLinecap="round" />
    </svg>
  );
}

export function EvidenceBadge({ type, conf }: { type: string; conf?: number }) {
  const e = ev(type);
  return (
    <span className="ev" style={{ ["--c" as string]: evColor(type) }} title={`${e.label}: ${e.hint}`}>
      <LineSample type={type} w={20} />
      {e.label}
      {conf != null && <span style={{ opacity: 0.75 }}>· {pct(conf)}</span>}
    </span>
  );
}

export const CLUSTER_VAR = (c?: string | null) => `var(--cl${(c || "").replace("CL:", "") || "0"}, var(--ink-3))`;
