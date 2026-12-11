import { useMemo, useState } from "react";
import { enc, J, useGet } from "../lib/api";
import { CLUSTER_VAR } from "../lib/evidence";
import { href } from "../lib/router";
import { ROLES, useRole } from "../lib/persona";
import { shortLabel } from "../lib/util";
import ForceGraph, { GLink, GNode } from "../components/ForceGraph";
import { Dot, IconArrow, Loading } from "../components/ui";

/** The brief's cluster view: mechanism clusters (left) · network (centre) · selected disease (right). */
export default function ClusterView() {
  const net = useGet<J>("/network");
  const cl = useGet<J[]>("/clusters");
  const role = useRole();
  const [sel, setSel] = useState<string | null>(null);
  const [cluster, setCluster] = useState<string | null>(null);
  const page = useGet<J>(sel ? `/disease/${enc(sel)}/page` : null);

  const graph = useMemo(() => {
    if (!net.data) return null;
    const nodes: GNode[] = net.data.nodes.map((n: J) => ({ id: n.id, label: n.label, type: "disease", cluster: n.cluster, size: 5 + (n.centrality / 100) * 11, note: `centrality ${Math.round(n.centrality)}` }));
    const links: GLink[] = net.data.edges.map((e: J) => ({
      source: e.source, target: e.target, evidence_type: e.evidence_type, confidence: Math.max(0.15, e.confidence), color: "var(--ink-3)", dash: e.bridge ? "6 5" : "", weak: e.bridge,
      label: `${e.bridge ? "Bridge across groups" : "Same group"} · similarity ${e.score.toFixed(2)}${e.shared.length ? " · shares " + e.shared.slice(0, 3).join(", ") : ""}`,
    }));
    return { nodes, links };
  }, [net.data]);

  if (!net.data || !cl.data || !graph) return <Loading label="Loading the network…" />;
  const node = sel ? net.data.nodes.find((n: J) => n.id === sel) : null;
  const byId = new Map<string, J>(net.data.nodes.map((n: J) => [n.id, n]));
  const bridges: { other: J; score: number; shared: string[] }[] = sel ? net.data.edges.filter((e: J) => e.bridge && (e.source === sel || e.target === sel)).map((e: J) => ({ other: byId.get(e.source === sel ? e.target : e.source)!, score: e.score, shared: e.shared })) : [];
  const same = sel ? net.data.edges.filter((e: J) => !e.bridge && (e.source === sel || e.target === sel)).length : 0;
  const pgs: J[] = page.data?.disease?.patient_groups ?? [];

  return (
    <div className="wrap" style={{ paddingTop: 32 }}>
      <p className="muted small" style={{ maxWidth: "70ch", margin: "0 0 20px" }}>
        {net.data.nodes.length} diseases grouped by shared mechanism and symptoms, not by name. Pick a group on the left or a disease in the map to see what connects it, and where the connections cross groups.
      </p>
      <div className="panes">
        <aside className="pane" aria-label="Mechanism groups">
          <h3>Mechanism clusters · {cl.data.length}</h3>
          <div className="cl-list">
            {cl.data.map((c) => (
              <button key={c.id} type="button" className="cl-row" aria-pressed={cluster === c.id} onClick={() => setCluster(cluster === c.id ? null : c.id)}>
                <span className="dot" style={{ background: CLUSTER_VAR(c.id) }} aria-hidden="true" />
                <span>{shortLabel(c.label).replace(/ degradation block| \(mucopolysaccharide\)/g, "")}</span>
                <small>{c.size}</small>
              </button>
            ))}
          </div>
          <div className="key" aria-label="Legend">
            <span><svg width="26" height="14"><circle cx="5" cy="7" r="3" fill="var(--ink-3)" /><circle cx="19" cy="7" r="6" fill="var(--ink-3)" /></svg>Node size = centrality (how connected a disease is within its group)</span>
            <span><svg width="26" height="6"><line x1="0" y1="3" x2="26" y2="3" stroke="var(--ink-3)" strokeWidth="2" /></svg>Similar symptoms, same group</span>
            <span><svg width="26" height="6"><line x1="0" y1="3" x2="26" y2="3" stroke="var(--ink-3)" strokeWidth="2" strokeDasharray="6 5" /></svg>Bridge: similar symptoms, different group</span>
          </div>
          {cluster && <p style={{ margin: "16px 0 0" }}><a className="btn ghost sm" href={href("explore", "clusters", cluster)}>Open this group <IconArrow size={14} /></a></p>}
        </aside>

        <section className="pane center" aria-label="Disease network">
          <ForceGraph nodes={graph.nodes} links={graph.links} labels="hover" selected={sel} highlight={cluster ? (n) => n.cluster === cluster : null}
            label="Network of all diseases; colour is mechanism group, size is centrality, dashed lines are bridges between groups" onOpen={(n) => setSel(n.id)} />
          <p className="figcap" style={{ margin: 0, padding: "10px 16px", borderTop: "1px solid var(--rule)" }}>
            <b>FIG. 01</b> · Symptom-similarity network · Source: HPO annotations, information-content-weighted Jaccard · all links <b>inferred</b>. Layout is for readability: distance means little.
          </p>
        </section>

        <aside className="pane right" aria-label="Selected disease" aria-live="polite">
          <h3>Selected disease</h3>
          {!node ? (
            <p className="pane-empty">Click a disease in the map to see its group, how central it is, the bridges it has to other groups and the patient groups around it.</p>
          ) : (
            <>
              <p className="sel-title">{node.label}</p>
              <p className="row" style={{ gap: 8, margin: 0, fontFamily: "var(--f-ui)", fontSize: 13.5, color: "var(--ink-2)" }}><Dot cluster={node.cluster} />{shortLabel(cl.data.find((c) => c.id === node.cluster)?.label ?? "")}</p>
              <div className="meter"><span>Centrality {Math.round(node.centrality)} / 100</span><div className="track"><i style={{ width: `${node.centrality}%` }} /></div></div>
              <div className="kv"><span>GENES</span><span>{node.genes.length ? node.genes.join(", ") : "none mapped"}</span></div>
              <div className="kv"><span>STRONGEST LINKS ON THE MAP</span><span>{same} within its group · {bridges.length} bridge{bridges.length === 1 ? "" : "s"} to other groups. Open the disease for the full list.</span></div>
              {bridges.length > 0 && (
                <div className="kv"><span>BRIDGES WORTH EXPLORING</span>
                  {bridges.slice(0, 4).map((b) => <a key={b.other.id} href={href("disease", b.other.id)} style={{ display: "block" }}><Dot cluster={b.other.cluster} /> {b.other.label}<span className="muted"> · {b.score.toFixed(2)}</span></a>)}
                </div>
              )}
              <div className="kv"><span>PATIENT GROUPS</span>
                {page.loading ? <span className="muted">Loading…</span> : pgs.length ? pgs.slice(0, 3).map((g) => <span key={g.id}>{g.label}{!g.verified && <span className="muted"> · unverified</span>}</span>) : <span className="muted">None indexed for this disease.</span>}
              </div>
              <p style={{ margin: "18px 0 0" }}><a className="btn" href={href("disease", node.id)}>Explore connections <IconArrow size={14} /></a></p>
            </>
          )}
          <p className="fine" style={{ margin: "26px 0 0", paddingTop: 14, borderTop: "1px solid var(--rule)" }}>Viewing as · {ROLES[role].label}</p>
        </aside>
      </div>
    </div>
  );
}
