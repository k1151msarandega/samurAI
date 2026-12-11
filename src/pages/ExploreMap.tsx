import { useState } from "react";
import { J, useGet } from "../lib/api";
import { CLUSTER_VAR } from "../lib/evidence";
import { go, href } from "../lib/router";
import { shortLabel } from "../lib/util";
import { ErrorBox, Loading } from "../components/ui";

/** Disease map: one dot per disease, placed by similarity of recorded features, coloured by mechanism group. */
export default function MapTab() {
  const m = useGet<J>("/map");
  const cl = useGet<J[]>("/clusters");
  const [sel, setSel] = useState<J | null>(null);
  const [only, setOnly] = useState<string | null>(null);
  if (m.error) return <ErrorBox error={m.error} />;
  if (!m.data) return <Loading />;
  const W = 720, H = 520, pad = 28, X = (v: number) => pad + v * (W - pad * 2), Y = (v: number) => pad + (1 - v) * (H - pad * 2);
  const pts: J[] = m.data.points;
  return (
    <div className="wrap" style={{ paddingTop: 28 }}>
      <p className="lede" style={{ maxWidth: "66ch" }}>Each dot is a disease. Dots that sit close have similar recorded clinical features. Colour is the mechanism group. It uses only the recorded features, not the AI model.</p>
      <p className="callout warn" style={{ maxWidth: "70ch" }}>{m.data.note} These two axes keep {Math.round(m.data.variance_explained * 100)}% of the variation in {m.data.n_features} features.</p>
      <div className="legend-inline" role="group" aria-label="Filter by mechanism group">
        {(cl.data ?? []).map((c) => (
          <button key={c.id} type="button" className="chip" aria-pressed={only === c.id} onClick={() => setOnly(only === c.id ? null : c.id)}>
            <span className="dot" style={{ background: CLUSTER_VAR(c.id), display: "inline-block", width: 9, height: 9, borderRadius: 9, marginRight: 6 }} />{shortLabel(c.label)}
          </button>
        ))}
      </div>
      <div className="card pad-s" style={{ marginTop: 12 }}>
        <svg viewBox={`0 0 ${W} ${H}`} style={{ width: "100%", height: "auto" }} role="group" aria-label={`Map of ${pts.length} diseases`}>
          {pts.map((p) => {
            const dim = only && p.cluster !== only;
            return (
              <circle key={p.id} cx={X(p.x)} cy={Y(p.y)} r={sel?.id === p.id ? 8 : 5.5} fill={CLUSTER_VAR(p.cluster)} opacity={dim ? 0.12 : 0.9} stroke="var(--paper)" strokeWidth="1"
                tabIndex={dim ? -1 : 0} role="link" aria-label={`${p.label}, ${p.n_features} recorded features`} style={{ cursor: "pointer" }}
                onMouseEnter={() => setSel(p)} onFocus={() => setSel(p)} onClick={() => go(href("disease", p.id))}
                onKeyDown={(e) => { if (e.key === "Enter") go(href("disease", p.id)); }}><title>{p.label}</title></circle>
            );
          })}
        </svg>
        <p className="small" style={{ margin: "8px 4px 0", minHeight: 22 }} role="status">{sel ? <><b>{sel.label}</b> · {sel.n_features} recorded features · <a href={href("disease", sel.id)}>open</a></> : "Hover, focus or tap a dot to see its name. Press Enter to open it."}</p>
      </div>
    </div>
  );
}
