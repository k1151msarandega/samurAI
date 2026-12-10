import { useMemo, useState } from "react";
import { J, useGet } from "../lib/api";
import { CLUSTER_VAR, EvidenceBadge } from "../lib/evidence";
import { go, href } from "../lib/router";
import { shortLabel } from "../lib/util";
import { Bar, Dot, ErrorBox, Loading } from "../components/ui";

const PROJ = [["pca", "PCA"], ["umap", "UMAP"], ["tsne", "t-SNE"]] as const;
const W = 640, H = 480, PAD = 30;
const pc = (v: number) => (v * 100).toFixed(1) + "%";

/** Disease map: every disease placed by symptom similarity, plus the 5-nearest-neighbour guess of its mechanism (data from scripts/export_embeddings.py). */
export default function MapTab() {
  const e = useGet<J>("/embeddings");
  const cl = useGet<J[]>("/clusters");
  const [proj, setProj] = useState<(typeof PROJ)[number][0]>("pca");
  const [sel, setSel] = useState<string | null>(null);
  const [hov, setHov] = useState<string | null>(null);
  const [q, setQ] = useState("");
  const [table, setTable] = useState(false);

  const rows: J[] = e.data?.diseases ?? [];
  const pos = useMemo(() => {
    const pts = rows.map((r) => r.coords[proj + "2"] as number[]);
    if (!pts.length) return new Map<string, [number, number]>();
    const xs = pts.map((p) => p[0]), ys = pts.map((p) => p[1]);
    const x0 = Math.min(...xs), x1 = Math.max(...xs), y0 = Math.min(...ys), y1 = Math.max(...ys);
    const m = new Map<string, [number, number]>();
    rows.forEach((r, i) => m.set(r.id, [PAD + ((pts[i][0] - x0) / (x1 - x0 || 1)) * (W - 2 * PAD), PAD + (1 - (pts[i][1] - y0) / (y1 - y0 || 1)) * (H - 2 * PAD)]));
    return m;
  }, [rows, proj]);
  const mechName = useMemo(() => {
    const m = new Map<string, string>([["other", "Other (small mechanism groups)"]]);
    rows.forEach((r) => m.set(r.mechanism, r.mechanism_label));
    return m;
  }, [rows]);

  if (e.error) return <div className="wrap" style={{ paddingTop: 40 }}><ErrorBox error={e.error} /></div>;
  if (!e.data) return <Loading />;
  const meta = e.data.meta, sc = meta.scores;
  const byId = new Map<string, J>(rows.map((r) => [r.id, r]));
  const s = sel ? byId.get(sel) : null;
  const ring = new Set<string>(s ? s.neighbors.map((n: J) => n.id) : []);
  const needle = q.trim().toLowerCase();
  const matches = needle ? rows.filter((r) => r.label.toLowerCase().includes(needle) || r.genes.some((g: string) => g.toLowerCase().includes(needle))) : [];
  const matchSet = new Set<string>(matches.map((r) => r.id));
  const dim = (id: string) => (needle && matches.length ? !matchSet.has(id) : false);
  const pick = (id: string | null) => { setSel(id); setHov(null); };
  const label = (id: string) => byId.get(id)?.label ?? id;
  const grp = (c?: string | null) => (c || "").replace("CL:", "");
  const proj_label = PROJ.find(([k]) => k === proj)![1];
  const hid = hov ?? sel;
  const hp = hid ? pos.get(hid) : null;

  return (
    <div className="wrap" style={{ paddingTop: 40 }}>
      <div className="callout warn"><div><b>A way to look around, not a predictor.</b> Diseases sit close together when their symptoms are similar. The mechanism guess for each disease comes from a simple nearest-neighbour method that also uses what its gene does and is labelled <b>predicted</b>. None of it is evidence.</div></div>

      <div className="score" style={{ margin: "32px 0 12px", gridTemplateColumns: "repeat(3, 1fr)" }}>
        <div className="card"><span>Symptoms + gene function</span><b>{pc(sc.heldout_gene_fusion_accuracy[0])}</b><p className="fine" style={{ margin: 0 }}>of mechanisms right on genes it has never seen (95% interval {pc(sc.heldout_gene_fusion_accuracy[1])} to {pc(sc.heldout_gene_fusion_accuracy[2])}). This is the guess shown on the map.</p></div>
        <div className="card"><span>Symptoms alone</span><b>{pc(sc.heldout_gene_symptoms_only_accuracy[0])}</b><p className="fine" style={{ margin: 0 }}>Same test, using only the symptom list.</p></div>
        <div className="card"><span>Always guess the biggest group</span><b>{pc(sc.heldout_gene_majority_accuracy[0])}</b><p className="fine" style={{ margin: 0 }}>The bar to beat: no use of the data at all.</p></div>
      </div>
      <p className="fine" style={{ maxWidth: "70ch" }}>How the guess works: for each disease, find the 5 most similar diseases twice, once by shared symptoms (rare symptoms count for more) and once by what their genes do (pathways and functions), ignoring any disease that shares its gene. The two votes are combined, weighting gene function more (70/30, a weight chosen after trying two, so the score is slightly optimistic). Scores come from hiding every disease of a gene at a time. <b>Gene function is an extra input, not a symptom result:</b> the curated mechanism is itself assigned from the gene, so this is closer to looking up what a gene does than to working out a mechanism from symptoms, which alone reach only {pc(sc.heldout_gene_symptoms_only_accuracy[0])}. Counting a guess as right if it matches any mechanism a gene is documented to act through (nine genes have more than one, from rules written after seeing the model's mistakes, so not a blind test), it is {pc(sc.heldout_gene_fusion_any_match_accuracy[0])} right.</p>

      <h2 style={{ margin: "48px 0 8px" }}>Explore the {rows.length} diseases</h2>
      <p className="muted" style={{ marginBottom: 22 }}>Click a dot to see its most similar diseases and how the guess compares with the curated mechanism. Colour = mechanism group.</p>

      <div className="split map">
        <div className="card" style={{ padding: 0, overflow: "hidden" }}>
          <div className="row" style={{ gap: 10, flexWrap: "wrap", padding: "14px 16px", borderBottom: "1px solid var(--rule)" }}>
            <div className="chips" role="group" aria-label="Map layout">
              {PROJ.map(([k, l]) => <button key={k} type="button" className={"chip sm" + (k === proj ? " on" : "")} aria-pressed={k === proj} onClick={() => setProj(k)}>{l}</button>)}
            </div>
            <input className="input" style={{ flex: "1 1 180px", padding: "8px 12px", fontSize: 14 }} type="search" value={q} placeholder="Find a disease or gene"
              aria-label="Find a disease or gene on the map" onChange={(ev) => setQ(ev.target.value)}
              onKeyDown={(ev) => { if (ev.key === "Enter" && matches[0]) { pick(matches[0].id); } }} />
          </div>
          {needle && <p className="fine" style={{ margin: 0, padding: "8px 16px 0" }} aria-live="polite">{matches.length ? `${matches.length} match${matches.length > 1 ? "es" : ""} highlighted. ` : "No match. "}{matches.slice(0, 5).map((m) => <button key={m.id} type="button" className="chip sm" style={{ margin: "4px 6px 0 0" }} onClick={() => pick(m.id)}>{m.label}</button>)}</p>}
          <svg viewBox={`0 0 ${W} ${H}`} style={{ width: "100%", height: "auto", display: "block", touchAction: "manipulation" }} role="group" aria-label={`Map of ${rows.length} diseases placed by symptom similarity (${proj_label}). Use Tab to move between diseases and Enter to select one.`}>
            {rows.map((r) => {
              const p = pos.get(r.id)!, isSel = r.id === sel, isMatch = matchSet.has(r.id), isNb = ring.has(r.id);
              return (
                <g key={r.id} tabIndex={0} role="button" aria-label={`${r.label}. Mechanism group ${grp(r.cluster)}.${isSel ? " Selected." : ""}`} aria-pressed={isSel} style={{ cursor: "pointer", outline: "none" }}
                  opacity={dim(r.id) ? 0.2 : 1} onClick={() => pick(isSel ? null : r.id)} onMouseEnter={() => setHov(r.id)} onMouseLeave={() => setHov(null)}
                  onFocus={() => setHov(r.id)} onBlur={() => setHov(null)} onKeyDown={(ev) => { if (ev.key === "Enter" || ev.key === " ") { ev.preventDefault(); pick(isSel ? null : r.id); } }}>
                  <circle cx={p[0]} cy={p[1]} r={16} fill="transparent" />
                  {isNb && <circle cx={p[0]} cy={p[1]} r={11} fill="none" stroke="var(--ink)" strokeWidth="1.5" strokeDasharray="3 3" />}
                  <circle cx={p[0]} cy={p[1]} r={isSel ? 9 : isMatch ? 8 : 6} fill={CLUSTER_VAR(r.cluster)} stroke={isSel || isMatch || hov === r.id ? "var(--ink)" : "var(--card)"} strokeWidth={isSel ? 3 : isMatch || hov === r.id ? 2.5 : 1.5} />
                </g>
              );
            })}
            {hid && hp && (
              <g className="graph-node" aria-hidden="true"><text x={hp[0] > W * 0.62 ? hp[0] - 12 : hp[0] + 12} y={hp[1] - 10} textAnchor={hp[0] > W * 0.62 ? "end" : "start"}>{label(hid)}</text></g>
            )}
          </svg>
          <div className="glegend">
            {(cl.data ?? []).map((c) => <span key={c.id}><Dot cluster={c.id} />{shortLabel(c.label)}</span>)}
            {s && <span><svg viewBox="0 0 24 8"><circle cx="12" cy="4" r="3.2" fill="none" stroke="var(--ink)" strokeWidth="1.2" strokeDasharray="2 2" /></svg>10 most similar by symptoms</span>}
          </div>
          <div className="figcap" style={{ margin: 0, padding: "12px 16px 14px" }}>
            <b>FIG. 01</b> · Diseases placed by symptom similarity ({proj_label} of HPO symptom profiles, rarer symptoms weighted more). Source: HPO release {meta.hpo_release}; curated gene-to-mechanism assignments (flagged unverified). Model: 5-nearest-neighbour guess of mechanism from symptoms and gene function, {pc(sc.heldout_gene_fusion_accuracy[0])} right on genes it has not seen (symptoms alone {pc(sc.heldout_gene_symptoms_only_accuracy[0])}), against {pc(sc.heldout_gene_majority_accuracy[0])} for always guessing the biggest group. Positions use symptoms only. Distances in a projection are not real distances.
            <div><button type="button" className="toggle" aria-expanded={table} onClick={() => setTable(!table)}>{table ? "Hide data table ↑" : "Show data table ↓"}</button></div>
            {table && (
              <div className="tscroll" style={{ marginTop: 12, maxHeight: 360, overflowY: "auto" }}>
                <table className="data"><caption className="fine" style={{ textAlign: "left", padding: "0 0 8px" }}>Position on the {proj_label} map and mechanism guess for each disease.</caption>
                  <thead><tr><th>Disease</th><th>Group</th><th>Curated mechanism</th><th>Guess (predicted)</th><th>x</th><th>y</th></tr></thead>
                  <tbody>{rows.map((r) => <tr key={r.id}><td><a href={href("disease", r.id)}>{r.label}</a></td><td>{grp(r.cluster)}</td><td>{r.mechanism_label}</td><td>{mechName.get(r.predicted_class) ?? r.predicted_class}</td><td>{r.coords[proj + "2"][0].toFixed(2)}</td><td>{r.coords[proj + "2"][1].toFixed(2)}</td></tr>)}</tbody></table>
              </div>
            )}
          </div>
        </div>

        <div>
          {s ? (
            <div className="card">
              <h3 style={{ marginBottom: 4 }}><a href={href("disease", s.id)}>{s.label}</a></h3>
              <p className="fine" style={{ margin: "0 0 12px" }}><Dot cluster={s.cluster} /> Mechanism group {grp(s.cluster)} · {s.n_symptoms} recorded symptoms</p>
              {s.genes.length > 0 && <div className="chips" style={{ marginBottom: 14 }}>{s.genes.map((g: string) => <a key={g} className="chip sm" href={href("gene", g)}>{g}</a>)}</div>}
              <h4 style={{ margin: "0 0 4px" }}>Mechanism</h4>
              <p className="small" style={{ margin: "0 0 6px" }}>Curated (from its gene): <b>{s.mechanism_label}</b></p>
              <p className="small" style={{ margin: "0 0 6px" }}>Guess from symptoms and gene function: <b>{mechName.get(s.predicted_class) ?? s.predicted_class}</b> <EvidenceBadge type="predicted" /></p>
              <p className="fine" style={{ margin: "0 0 16px" }}>{s.predicted_correct ? "The guess agrees with the curated mechanism." : "The guess disagrees with the curated mechanism, which comes from the gene and is the one to rely on." + (s.predicted_correct_any_match ? " It matches another mechanism that this gene is documented to act through." : "")}</p>
              <h4 style={{ margin: "0 0 4px" }}>Most similar by symptoms</h4>
              <p className="fine" style={{ margin: "0 0 8px" }}>Similarity is shared symptoms, rarer ones counting more. The guess uses the five most similar diseases that do not share this gene.</p>
              {s.neighbors.map((n: J, i: number) => (
                <div className="conn" key={n.id} style={{ gridTemplateColumns: "1fr auto", padding: "10px 0", opacity: i < 5 ? 1 : 0.78 }}>
                  <div><button type="button" className="chip sm" onClick={() => pick(n.id)} aria-label={`Show ${n.label} on the map`}>{n.label}</button> <a className="fine" href={href("disease", n.id)}>open</a></div>
                  <div className="sim"><span>{n.similarity.toFixed(2)}</span><Bar value={n.similarity} max={0.8} /></div>
                </div>
              ))}
              <p style={{ marginTop: 14 }}><button className="btn ghost sm" type="button" onClick={() => go(href("disease", s.id))}>Open disease page</button> <button className="btn ghost sm" type="button" onClick={() => pick(null)}>Clear</button></p>
            </div>
          ) : (
            <div className="card"><h3 style={{ marginBottom: 8 }}>Pick a disease</h3><p className="muted small" style={{ margin: "0 0 14px" }}>Click a dot, search above, or choose from the list.</p>
              <select className="input" value="" onChange={(ev) => pick(ev.target.value || null)} aria-label="Choose a disease">
                <option value="">Choose…</option>{[...rows].sort((a, b) => a.label.localeCompare(b.label)).map((r) => <option key={r.id} value={r.id}>{r.label}</option>)}
              </select>
            </div>
          )}
          <p className="fine" style={{ marginTop: 14 }}>Exports for researchers: <code>data/remote/projector/vectors.tsv</code> and <code>metadata.tsv</code> open in the TensorFlow Projector.</p>
        </div>
      </div>
    </div>
  );
}