import { useMemo, useState } from "react";
import { enc, J, useGet } from "../lib/api";
import { EvidenceBadge } from "../lib/evidence";
import { go, href } from "../lib/router";
import ForceGraph, { GLink, GNode } from "../components/ForceGraph";
import { Bar, Loading } from "../components/ui";

function Splits({ ev }: { ev: J }) {
  const W = 560, H = 220, pad = 34, n = ev.splits.length, bw = (W - pad * 2) / n;
  return (
    <svg viewBox={`0 0 ${W} ${H}`} style={{ width: "100%", height: "auto" }} role="img" aria-label={`AUC per train/test split. GNN: ${ev.splits.map((s: J) => s.gnn).join(", ")}. Baseline: ${ev.splits.map((s: J) => s.baseline).join(", ")}.`}>
      {[0, 0.25, 0.5, 0.75, 1].map((v) => { const y = H - 34 - v * (H - 54); return <g key={v}><line x1={pad} x2={W - 8} y1={y} y2={y} stroke="var(--rule)" strokeDasharray={v === 0.5 ? "4 4" : ""} /><text x={pad - 6} y={y + 4} textAnchor="end" fontSize="11" fill="var(--ink-3)" fontFamily="var(--f-ui)">{v}</text></g>; })}
      {ev.splits.map((s: J, i: number) => {
        const x = pad + i * bw + bw * 0.14, w = bw * 0.34, h = (v: number) => v * (H - 54);
        return (
          <g key={s.seed}>
            <rect x={x} y={H - 34 - h(s.gnn)} width={w} height={h(s.gnn)} rx="3" fill="var(--ev-predicted)"><title>GNN {s.gnn}</title></rect>
            <rect x={x + w + 3} y={H - 34 - h(s.baseline)} width={w} height={h(s.baseline)} rx="3" fill="var(--ink-3)"><title>Baseline {s.baseline}</title></rect>
            <text x={x + w} y={H - 14} textAnchor="middle" fontSize="11.5" fill="var(--ink-2)" fontFamily="var(--f-ui)">split {s.seed}</text>
          </g>
        );
      })}
    </svg>
  );
}

function Panel({ id, label }: { id: string; label: string }) {
  const p = useGet<J>(`/disease/${enc(id)}/predictions?limit=8`);
  return (
    <div className="card">
      <h3 style={{ marginBottom: 4 }}><a href={href("disease", id)}>{label}</a></h3>
      <p className="fine" style={{ margin: "0 0 12px" }}>Predicted related diseases. Hypotheses, not evidence.</p>
      {!p.data && <Loading />}
      {p.data?.predictions.map((x: J) => <Row key={x.disease.id} a={id} x={x} />)}
    </div>
  );
}

function Row({ a, x }: { a: string; x: J }) {
  const o = useGet<J>(`/pair?a=${enc(a)}&b=${enc(x.disease.id)}`);
  const ov = o.data?.overlap;
  const why: string[] = [];
  if (ov?.shared_genes?.length) why.push("same gene " + ov.shared_genes.join(", "));
  if (ov?.same_cluster) why.push("same mechanism group");
  if (ov?.n_shared_features) why.push(`${ov.n_shared_features} shared symptoms (e.g. ${ov.top_shared_features.slice(0, 3).join(", ")})`);
  return (
    <div className="conn" style={{ gridTemplateColumns: "1fr auto" }}>
      <div>
        <h4><a href={href("disease", x.disease.id)}>{x.disease.label}</a></h4>
        {o.data?.verdict && <p className="small" style={{ margin: "4px 0 0", fontFamily: "var(--f-ui)", color: o.data.corroborated ? "var(--ink-2)" : "var(--ev-extracted)" }}><b>{o.data.corroborated ? "Corroborated." : "Model only."}</b> {o.data.verdict}</p>}
        <p className="small muted" style={{ margin: "4px 0 0", fontFamily: "var(--f-ui)" }}>{ov ? (why.length ? "They share: " + why.join("; ") + "." : "They share nothing direct in this graph; the model relies on indirect neighbours.") : "…"}</p>
      </div>
      <div style={{ display: "grid", gap: 8, justifyItems: "end" }}><EvidenceBadge type="predicted" /><div className="sim"><span>{x.score.toFixed(2)}</span><Bar value={x.score} /></div></div>
    </div>
  );
}

export default function PredictedTab() {
  const g = useGet<J>("/gnn");
  const [sel, setSel] = useState<string | null>(null);
  const graph = useMemo(() => {
    if (!g.data) return null;
    const nodes: GNode[] = g.data.nodes.map((n: J) => ({ id: n.id, label: n.label, type: "disease", cluster: n.cluster }));
    const links: GLink[] = g.data.edges.map((e: J) => ({ source: e.source, target: e.target, evidence_type: "predicted", confidence: 0.5 + (e.score - 0.5) * 0.6, label: `${e.score.toFixed(2)} · ${e.novel ? "novel" : "already linked"}` }));
    return { nodes, links };
  }, [g.data]);
  if (!g.data || !graph) return <Loading />;
  const m = g.data.model, ev = m?.multi_split_eval;
  const sn = g.data.nodes.find((n: J) => n.id === sel);
  return (
    <div className="wrap" style={{ paddingTop: 40 }}>
      <div className="callout warn"><div><b>These are a model's guesses, not findings.</b> A graph neural network read the atlas and proposed {m.n_predictions} links between diseases. Treat every one as a candidate to check.</div></div>

      <div className="score" style={{ margin: "32px 0 12px" }}>
        <div className="card"><span>GNN accuracy (AUC)</span><b>{ev?.gnn_mean ?? m.test_auc}</b><p className="fine" style={{ margin: 0 }}>{ev ? `± ${ev.gnn_sd} across ${ev.splits.length} splits` : "single split"}</p></div>
        <div className="card"><span>Simple baseline (AUC)</span><b>{ev?.baseline_mean ?? m.baseline_auc}</b><p className="fine" style={{ margin: 0 }}>{ev ? `± ${ev.baseline_sd}. ` : ""}{m.baseline}</p></div>
        <div className="card"><span>Verdict</span><b style={{ fontSize: "1.5rem", lineHeight: 1.2, marginTop: 14 }}>{ev?.gnn_beats_baseline ? "GNN is ahead" : "Baseline is ahead"}</b><p className="fine" style={{ margin: 0 }}>{ev?.gnn_beats_baseline ? "" : "And the GNN's score swings widely between splits. Expected on a graph this small."}</p></div>
      </div>
      <p className="fine" style={{ maxWidth: "70ch" }}>AUC: 0.5 is a coin flip, 1.0 is perfect. A fraction of known gene→disease links is hidden during training and used as the test. {m.name}, {m.layers} layers, {m.dim}-dimensional embeddings, {m.n_train_edges} training links over {m.n_nodes} nodes. Predicted-edge scores are percentile ranks, not probabilities.</p>

      {ev && <div className="card" style={{ margin: "28px 0", maxWidth: 680 }}><h4 style={{ marginBottom: 10 }}>Accuracy on each split</h4><Splits ev={ev} />
        <p className="fine" style={{ margin: "8px 0 0" }}><span style={{ color: "var(--ev-predicted)" }}>■</span> GNN &nbsp; <span style={{ color: "var(--ink-3)" }}>■</span> Baseline · dashed line = coin flip</p></div>}

      <h2 style={{ margin: "56px 0 8px" }}>Explore the {m.n_predictions} predicted links</h2>
      <p className="muted" style={{ marginBottom: 22 }}>Click a dot to see what the model predicts for that disease, and what the two diseases actually share. Colour = mechanism group.</p>
      <div className="split" style={{ gridTemplateColumns: "minmax(0, 1.7fr) minmax(0, 1fr)" }}>
        <div className="card" style={{ padding: 0, overflow: "hidden" }}>
          <ForceGraph nodes={graph.nodes} links={graph.links} labels="hover" selected={sel} label="Network of GNN-predicted links between diseases" onOpen={(n) => setSel(n.id)} />
          <div className="glegend"><span><svg viewBox="0 0 24 8"><line x1="1" y1="4" x2="23" y2="4" stroke="var(--ev-predicted)" strokeWidth="2.5" strokeDasharray="2 4" strokeLinecap="round" /></svg>Predicted link</span><span className="fine">Layout is for readability only: distance means nothing.</span></div>
        </div>
        <div>
          {sel && sn ? <Panel id={sel} label={sn.label} /> : (
            <div className="card"><h3 style={{ marginBottom: 8 }}>Pick a disease</h3><p className="muted small" style={{ margin: "0 0 14px" }}>Click a dot, or choose from the list.</p>
              <select className="input" value="" onChange={(e) => setSel(e.target.value || null)} aria-label="Choose a disease">
                <option value="">Choose…</option>{[...g.data.nodes].sort((a: J, b: J) => a.label.localeCompare(b.label)).map((n: J) => <option key={n.id} value={n.id}>{n.label}</option>)}
              </select>
            </div>
          )}
          {sel && <p style={{ marginTop: 14 }}><button className="btn ghost sm" type="button" onClick={() => go(href("disease", sel))}>Open disease page</button> <button className="btn ghost sm" type="button" onClick={() => setSel(null)}>Clear</button></p>}
          <p className="fine" style={{ marginTop: 14 }}>“They share” describes the graph, not the model's internal reasoning. A method like GNNExplainer would be needed for that.</p>
        </div>
      </div>
    </div>
  );
}
