import { ReactNode, useEffect, useMemo, useState } from "react";
import { enc, get, J, useGet } from "../lib/api";
import { CLUSTER_VAR, EVIDENCE, EvKey, EvidenceBadge, LineSample, ev } from "../lib/evidence";
import { go, href } from "../lib/router";
import { shortLabel } from "../lib/util";
import { ROLES, SecKey, useRole } from "../lib/persona";
import ForceGraph, { GLink, GNode } from "../components/ForceGraph";
import { Bar, Dot, ErrorBox, IconExt, Loading, NotLoaded } from "../components/ui";

function buildGraph(p: J): { nodes: GNode[]; links: GLink[] } {
  const d = p.disease, nodes = new Map<string, GNode>(), links: GLink[] = [];
  const add = (n: GNode) => { if (!nodes.has(n.id)) nodes.set(n.id, n); };
  add({ id: d.id, label: d.label, type: "disease", cluster: d.cluster });
  for (const e of d.gene_edges ?? []) { add({ id: e.source, label: e.source_label, type: "gene", note: "causes this disease" }); links.push({ source: e.source, target: d.id, evidence_type: e.evidence_type, confidence: e.confidence, label: "gene → disease · " + ev(e.evidence_type).label }); }
  for (const m of d.mechanisms_detail ?? []) { add({ id: m.id, label: shortLabel(m.label), type: "mechanism" }); links.push({ source: d.id, target: m.id, evidence_type: "curated", confidence: 0.7, label: "mechanism group (team-curated)" }); }
  for (const g of d.patient_groups ?? []) { add({ id: g.id, label: g.label, type: "patient_group", note: g.verified ? "verified" : "unverified seed" }); for (const s of g.shared_genes ?? []) if (nodes.has("GENE:" + s)) links.push({ source: g.id, target: "GENE:" + s, evidence_type: "curated", confidence: 0.6, label: "group focuses on this gene" }); }
  for (const c of (p.connections ?? []).slice(0, 7)) { add({ ...c.disease, note: `similarity ${c.score.toFixed(2)}` }); links.push({ source: d.id, target: c.disease.id, evidence_type: c.edge.evidence_type, confidence: c.edge.confidence, label: `${ev(c.edge.evidence_type).label} · similar features` }); }
  for (const x of (p.predictions ?? []).slice(0, 4)) { add({ ...x.disease, note: "predicted by GNN" }); links.push({ source: d.id, target: x.disease.id, evidence_type: "predicted", confidence: 0.5, label: `Predicted · score ${x.score.toFixed(2)}` }); }
  for (const f of [...(d.top_phenotypes ?? [])].sort((a: J, b: J) => b.ic - a.ic).slice(0, 6)) { add({ id: f.hpo, label: f.name, type: "phenotype", note: "rare feature" }); links.push({ source: d.id, target: f.hpo, evidence_type: f.evidence_codes?.some((c: string) => c !== "IEA") ? "observed" : "electronic", confidence: 0.6, label: "recorded feature" }); }
  return { nodes: [...nodes.values()], links };
}

function PlainWords({ p }: { p: J }) {
  const d = p.disease, a = p.action;
  const genes = d.genes?.length ? ` The gene${d.genes.length > 1 ? "s" : ""} linked to it: ${d.genes.join(", ")}.` : " No gene is mapped to it in this atlas.";
  const top = a.next_steps?.[0]?.step ?? "No supported next step was found in the loaded evidence.";
  const items = [
    ["What it is", `${d.label} sits in the group “${shortLabel(d.cluster_info.label)}”. ${d.n_phenotypes} clinical features are recorded for it.${genes}`],
    ["What it connects to", a.headline],
    ["What you could do this week", top],
  ];
  return (
    <div className="plain">
      {items.map(([k, v], i) => (
        <div className="item" key={k}><div className="k">{k}</div><p>{v}</p></div>
      ))}
      {p.explanation && (
        <details className="more" style={{ marginTop: 6 }}>
          <summary>In plainer language (AI-written, reviewed by other models)</summary>
          <div><p className="small" style={{ color: "var(--ink-2)" }}>{p.explanation}</p></div>
        </details>
      )}
    </div>
  );
}

function Connections({ p }: { p: J }) {
  return (
    <div>
      {p.connections.map((c: J) => (
        <div className="conn" key={c.disease.id}>
          <div>
            <h4><a href={href("disease", c.disease.id)}>{c.disease.label}</a></h4>
            <div className="meta">
              <span className="row" style={{ gap: 6 }}><Dot cluster={c.disease.cluster} />{c.same_cluster ? "same group" : "different group"}</span>
              {c.shared_genes.length > 0 && <span>shared gene: <b>{c.shared_genes.join(", ")}</b></span>}
              {c.shared_phenotypes.length > 0 && <span>{c.shared_phenotypes.length} shared features</span>}
              {c.same_gene_different_variants && <span className="tag warn">Same gene, different variants</span>}
            </div>
          </div>
          <div style={{ display: "grid", gap: 8, justifyItems: "end" }}>
            <EvidenceBadge type={c.edge.evidence_type} conf={c.edge.confidence} />
            <div className="sim" title="Information-content-weighted phenotype similarity"><span>similarity {c.score.toFixed(2)}</span><Bar value={c.score} max={0.7} /></div>
          </div>
          <div className="why">
            <details className="more">
              <summary>Why this link, and what supports it</summary>
              <div>
                <p className="small" style={{ margin: "0 0 10px" }}>{c.edge.explanation}</p>
                {c.shared_phenotypes.length > 0 && <div className="chips">{c.shared_phenotypes.map((f: J) => <span key={f.hpo} className="chip sm" title={`${f.hpo} · rarity ${f.ic}`}>{f.name}</span>)}</div>}
                {c.edge.contradicting_edges?.length > 0 && <p className="callout warn" style={{ marginTop: 12 }}>{c.edge.contradicting_edges.length} contradicting claim(s) on record.</p>}
              </div>
            </details>
          </div>
        </div>
      ))}
      {p.connections.length === 0 && <p className="muted">No connections above the similarity threshold in the loaded evidence.</p>}
    </div>
  );
}

function Leads({ p }: { p: J }) {
  const a = p.action;
  return (
    <div className="stack">
      {a.supported_leads.map((l: J, i: number) => (
        <div className="card lead" key={i}>
          <div className="row" style={{ justifyContent: "space-between", alignItems: "flex-start" }}>
            <h4>{l.who.label}</h4>
            {l.who.type === "patient_group" && !l.who.verified && <span className="tag warn">Unverified seed</span>}
          </div>
          <p className="why">{l.why}</p>
          {l.caveat && <p className="cav">Caveat: {l.caveat}</p>}
          <div className="row" style={{ marginTop: 14 }}>
            {l.who.type === "disease" && <a className="btn ghost sm" href={href("disease", l.who.id)}>Open this disease</a>}
            {l.who.url && <a className="btn ghost sm" href={l.who.url} target="_blank" rel="noreferrer">Website <IconExt /></a>}
          </div>
        </div>
      ))}
      {a.supported_leads.length === 0 && <div className="callout warn">No supported lead was found in the loaded evidence. See “What's unknown” below for what could change that.</div>}
      {a.unsupported_leads.length > 0 && (
        <>
          <h3 style={{ marginTop: 36 }}>Hypotheses</h3>
          <p className="fine" style={{ margin: "0 0 4px" }}>Not yet backed by independent evidence. Check each one before acting on it.</p>
          {a.unsupported_leads.map((l: J, i: number) => (
            <div className="conn" key={i}>
              <div>
                <h4><a href={href("disease", l.who.id)}>{l.who.label}</a></h4>
                <div className="meta">
                  {l.shared_genes?.length > 0 && <span>shared gene: <b>{l.shared_genes.join(", ")}</b></span>}
                  {l.shared_phenotypes?.length > 0 && <span>{l.shared_phenotypes.length} shared features</span>}
                </div>
              </div>
              <div className="sim"><span>similarity {(l.score ?? 0).toFixed(2)}</span><Bar value={l.score ?? 0} max={0.7} /></div>
              <div className="why small">{l.why} {l.caveat}</div>
              {l.same_gene_different_variants && <div className="callout warn" style={{ gridColumn: "1 / -1" }}>Same gene, different variants: check the mechanism before joining forces.</div>}
            </div>
          ))}
        </>
      )}
      <details className="more" style={{ marginTop: 24 }}>
        <summary>Next steps and what to verify</summary>
        <div>
          <ol className="small" style={{ paddingLeft: "1.2em" }}>
            {a.next_steps.map((s: J, i: number) => (
              <li key={i} style={{ marginBottom: 10 }}>{s.step}{s.verify?.length > 0 && <ul style={{ color: "var(--ink-3)" }}>{s.verify.map((v: string) => <li key={v}>Verify: {v}</li>)}</ul>}</li>
            ))}
          </ol>
        </div>
      </details>
    </div>
  );
}

function TrialList({ title, b }: { title: string; b: J }) {
  if (!b?.ok) return <div className="callout warn" style={{ marginTop: 16 }}><div><b>{title}:</b> couldn't reach the source just now ({b?.error ?? "unknown error"}). That is not the same as “nothing new”.</div></div>;
  const items: J[] = b.items ?? [];
  return (
    <div style={{ marginTop: 22 }}>
      <h4>{title}</h4>
      <p className="fine" style={{ margin: "4px 0 6px" }}>{b.total ?? items.length} matching · retrieved {b.retrieved}{b.cached ? " (cached)" : ""} · <a href={b.url} target="_blank" rel="noreferrer">see all</a></p>
      {items.length === 0 && <p className="muted small">None found for this search wording.</p>}
      {items.map((i: J) => (
        <div className="trial" key={i.nct}>
          <h5><a href={i.url} target="_blank" rel="noreferrer">{i.title}</a></h5>
          <div className="meta"><span>{i.nct}</span><span>{i.status}</span>{i.phase && <span>{i.phase}</span>}{i.last_update && <span>updated {i.last_update}</span>}{i.countries?.length > 0 && <span>{i.countries.slice(0, 4).join(", ")}</span>}</div>
        </div>
      ))}
    </div>
  );
}

function Claims({ id }: { id: string }) {
  const s = useGet<J>(`/disease/${enc(id)}/claims`);
  if (!s.data) return null;
  const c = s.data;
  return (
    <div className="card" style={{ marginTop: 16 }}>
      <h4 style={{ marginTop: 0 }}>Claims read from paper abstracts <span className="tag warn">hypotheses</span></h4>
      <p className="small" style={{ marginTop: 0 }}>{c.label} Every claim below quotes the sentence it came from, word for word.</p>
      {!c.loaded && <NotLoaded>AI-extracted claims. They appear after the data refresh has run the extraction step.</NotLoaded>}
      {c.loaded && c.claims.length === 0 && <p className="small muted">No extracted claims mention this disease yet.</p>}
      {c.claims.map((x: J, i: number) => (
        <blockquote key={i} style={{ margin: "12px 0", paddingLeft: 12, borderLeft: "3px solid var(--ev-extracted)" }}>
          <p style={{ margin: 0 }}>“{x.quote}”</p>
          <p className="small" style={{ margin: "4px 0 0" }}>{x.subject} <i>{x.relation}</i> {x.object} · stance: {x.stance} · <a href={x.url} target="_blank" rel="noreferrer noopener">PMID {x.pmid} <IconExt /></a></p>
        </blockquote>
      ))}
    </div>
  );
}

function Live({ id }: { id: string }) {
  const [s, set] = useState<{ loading: boolean; data: J | null; error: string | null }>({ loading: false, data: null, error: null });
  const [country, setCountry] = useState("");
  useEffect(() => { set({ loading: false, data: null, error: null }); setCountry(""); }, [id]);
  const run = () => { set({ loading: true, data: null, error: null }); get(`/disease/${enc(id)}/live`, { fresh: true }).then((d) => set({ loading: false, data: d, error: null }), (e) => set({ loading: false, data: null, error: e.message })); };
  const d = s.data;
  const countries: string[] = d ? [...new Set<string>([...(d.trials?.items ?? []), ...(d.upcoming_trials?.items ?? [])].flatMap((i: J) => i.countries ?? []))].sort() : [];
  const filt = (b: J) => (country && b?.ok ? { ...b, items: (b.items ?? []).filter((i: J) => (i.countries ?? []).includes(country)) } : b);
  return (
    <div className="card">
      <p className="small" style={{ marginTop: 0 }}>Looked up from ClinicalTrials.gov and PubMed when you press the button, so it is current rather than a saved copy. The atlas has not vetted these trials or papers.</p>
      <button className="btn" type="button" onClick={run} disabled={s.loading}>{s.loading ? "Checking…" : d ? "Check again" : "Check for new research now"}</button>
      {s.error && <div className="callout warn" style={{ marginTop: 16 }}>Live lookup failed: {s.error}</div>}
      {d && (
        <>
          <p className="fine" style={{ marginTop: 16 }}>Searched as: <i>{d.name_used}</i></p>
          {countries.length > 0 && (
            <label className="fine" style={{ display: "block", maxWidth: 320, margin: "10px 0" }}>Trials listing a country (your location isn't stored)
              <select className="input" value={country} onChange={(e) => setCountry(e.target.value)} style={{ marginTop: 6 }}>
                <option value="">All countries</option>{countries.map((c) => <option key={c}>{c}</option>)}
              </select>
            </label>
          )}
          {country && <p className="callout" style={{ marginTop: 8 }}>A trial not listing {country} is not the same as none being possible: ask the sponsor or a patient group about travel or remote options.</p>}
          <TrialList title="Not yet recruiting (upcoming)" b={filt(d.upcoming_trials)} />
          <TrialList title="Active trials, most recently updated" b={filt(d.trials)} />
          {d.papers?.ok && (
            <div style={{ marginTop: 22 }}>
              <h4>Newest papers (last 12 months)</h4>
              <p className="fine" style={{ margin: "4px 0 6px" }}>{d.papers.total ?? d.papers.items?.length} matching · retrieved {d.papers.retrieved} · <a href={d.papers.url} target="_blank" rel="noreferrer">see all</a></p>
              {(d.papers.items ?? []).map((i: J) => <div className="trial" key={i.url}><h5><a href={i.url} target="_blank" rel="noreferrer">{i.title}</a></h5><div className="meta"><span>{i.journal}</span><span>{i.date}</span></div></div>)}
            </div>
          )}
        </>
      )}
    </div>
  );
}

function Genes({ p }: { p: J }) {
  if (!p.genes.length) return <p className="muted">No gene is mapped to this disease in the atlas.</p>;
  return (
    <div className="grid g2">
      {p.genes.map((g: J) => {
        const dr = g.drugs ?? {};
        return (
          <div className="card" key={g.id}>
            <h3><a href={href("gene", g.label)}>{g.label}</a></h3>
            {g.protein_name && <p className="small muted" style={{ margin: "4px 0 12px" }}>{g.protein_name}</p>}
            {!g.uniprot ? <NotLoaded>protein, structure and drug details for this gene.</NotLoaded> : (
              <>
                <div className="row" style={{ gap: 8, marginBottom: 12 }}>
                  <a className="chip sm" href={`https://www.uniprot.org/uniprotkb/${g.uniprot}`} target="_blank" rel="noreferrer">UniProt {g.uniprot} <IconExt /></a>
                  {g.alphafold_url && <a className="chip sm" href={g.alphafold_url} target="_blank" rel="noreferrer">AlphaFold structure <IconExt /></a>}
                  {g.opentargets_url && <a className="chip sm" href={g.opentargets_url} target="_blank" rel="noreferrer">Open Targets <IconExt /></a>}
                </div>
                {g.tractability?.length > 0 && <p className="small" style={{ margin: "0 0 8px" }}><b>Tractability:</b> {g.tractability.slice(0, 5).join(", ")}</p>}
                {dr.count ? <p className="small" style={{ margin: 0 }}>{dr.count} known drug or candidate record(s), e.g. {(dr.top ?? []).slice(0, 3).map((x: J) => `${x.drug} (${x.stage})`).join(", ")}. A drug acting on this target is not evidence it helps this disease.</p> : "drugs" in g ? <p className="small muted" style={{ margin: 0 }}>No known drugs recorded for this target in Open Targets.</p> : null}
                <p className="fine" style={{ marginTop: 12 }}>A predicted structure shows what a protein may look like. It does not show how a variant causes disease.</p>
              </>
            )}
          </div>
        );
      })}
    </div>
  );
}

function Features({ d }: { d: J }) {
  const [by, setBy] = useState<"ic" | "name">("ic");
  const rows = useMemo(() => [...d.top_phenotypes].sort((a: J, b: J) => (by === "ic" ? b.ic - a.ic : a.name.localeCompare(b.name))), [d, by]);
  const max = Math.max(...rows.map((r: J) => r.ic), 1);
  return (
    <>
      <p className="fine" style={{ marginBottom: 10 }}>Showing {rows.length} of {d.n_phenotypes} recorded features. Rarer features (longer bar) say more about this specific disease.</p>
      <div className="tscroll card pad-s">
        <table className="data">
          <thead><tr>
            <th aria-sort={by === "name" ? "ascending" : undefined}><button type="button" onClick={() => setBy("name")}>Feature {by === "name" && "↑"}</button></th>
            <th aria-sort={by === "ic" ? "descending" : undefined}><button type="button" onClick={() => setBy("ic")}>Rarity {by === "ic" && "↓"}</button></th>
            <th>Evidence code</th><th>HPO</th>
          </tr></thead>
          <tbody>
            {rows.map((r: J) => (
              <tr key={r.hpo}>
                <td>{r.name}</td>
                <td style={{ minWidth: 140 }}><Bar value={r.ic} max={max} /></td>
                <td>{(r.evidence_codes ?? []).join(", ")}</td>
                <td><a href={`https://hpo.jax.org/browse/term/${r.hpo}`} target="_blank" rel="noreferrer">{r.hpo}</a></td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </>
  );
}

export default function Disease({ id }: { id?: string }) {
  const { data: p, error, loading } = useGet<J>(id ? `/disease/${enc(id)}/page` : null);
  const [active, setActive] = useState("connections");
  const graph = useMemo(() => (p ? buildGraph(p) : null), [p]);
  const role = useRole();
  const meta = useGet<J>("/meta");
  const [table, setTable] = useState(false);

  useEffect(() => {
    if (!p) return;
    const els = ROLES[role].order.map((k) => document.getElementById(k)).filter(Boolean) as HTMLElement[];
    const io = new IntersectionObserver((es) => { const v = es.filter((e) => e.isIntersecting).sort((a, b) => a.boundingClientRect.top - b.boundingClientRect.top)[0]; if (v) setActive(v.target.id); }, { rootMargin: "-140px 0px -60% 0px" });
    els.forEach((e) => io.observe(e));
    return () => io.disconnect();
  }, [p, role]);

  if (loading && !p) return <Loading label="Loading disease…" />;
  if (error || !p) return <ErrorBox error={error ?? "Unknown disease"} />;
  const d = p.disease, a = p.action, gnn = p.gnn, ev2 = gnn?.multi_split_eval;
  const jump = (k: string) => (e: React.MouseEvent) => { e.preventDefault(); document.getElementById(k)?.scrollIntoView({ behavior: "smooth", block: "start" }); };
  const rel = meta.data?.hpo_release ?? "";
  const labelOf = (id: string) => graph?.nodes.find((n) => n.id === id)?.label ?? id;

  const defs: Record<SecKey, { nav: string; headline: string; sub: ReactNode; body: ReactNode; cap?: ReactNode }> = {
    connections: { nav: "Connections", headline: "Who shares this disease's characteristics?", sub: `Diseases that share genes, a mechanism group or clinical features with ${d.label}. Each link shows how it was established.`, body: <Connections p={p} />,
      cap: <>Source: HPO phenotype.hpoa {rel} · information-content-weighted Jaccard over recorded features · evidence: <b>inferred</b>.</> },
    leads: { nav: "Leads", headline: "What useful work exists, and what to do next.", sub: "Supported leads rest on loaded evidence. Hypotheses need checking before you act on them.", body: <Leads p={p} /> },
    research: { nav: "Live research", headline: "What is being studied right now.", sub: "Upcoming and recruiting trials and the newest papers, fetched when you ask, so they are current.", body: <><Live id={d.id} /><Claims id={d.id} /></>,
      cap: <>Source: ClinicalTrials.gov and PubMed, queried live. Not vetted by the atlas.</> },
    genes: { nav: "Genes & drugs", headline: "The genes behind it.", sub: "Public protein and target information for the genes linked to this disease.", body: <Genes p={p} />,
      cap: <>Source: UniProt, AlphaFold DB, Open Targets (where loaded).</> },
    features: { nav: "Features", headline: "How it presents.", sub: "Clinical features recorded for this disease, rarest first. Rarer features say more about this specific disease.", body: <Features d={d} />,
      cap: <>Source: Human Phenotype Ontology {rel}, phenotype.hpoa annotations.</> },
    groups: { nav: "Patient groups", headline: "Who is already working on it.", sub: "Communities and foundations that share a gene with, or list, this disease.",
      body: d.patient_groups.length === 0 ? <p className="muted">No patient group is indexed for this disease. The closest related communities appear under Leads.</p> : (
        <div className="grid g2">
          {d.patient_groups.map((g: J) => (
            <div className="card" key={g.id}>
              <div className="row" style={{ justifyContent: "space-between", alignItems: "flex-start" }}><h4>{g.label}</h4>{!g.verified && <span className="tag warn">Unverified seed</span>}</div>
              <p className="small muted" style={{ margin: "8px 0 12px" }}>Shares {g.shared_genes?.join(", ") || "no gene"} with this disease.</p>
              {g.url && <a className="btn ghost sm" href={g.url} target="_blank" rel="noreferrer">Visit website <IconExt /></a>}
            </div>
          ))}
        </div>),
      cap: <>Source: team-curated seed list of patient organisations; not yet verified against NORD, Orphanet or Global Genes.</> },
    predicted: { nav: "Predicted", headline: "What a model guesses. Not evidence.",
      sub: <>A graph neural network's candidates.{gnn && <> On held-out tests it scored AUC {gnn.test_auc} against {gnn.baseline_auc} for a simple symptom-similarity baseline{ev2 && !ev2.gnn_beats_baseline ? ", which does better on a graph this small" : ""}. <a href={href("explore", "predicted")}>How the model works</a>.</>}</>,
      body: p.predictions.length === 0 ? <NotLoaded>graph neural network predictions for this disease.</NotLoaded> : (
        <div>{p.predictions.map((x: J) => (
          <div className="conn" key={x.disease.id}>
            <h4><a href={href("disease", x.disease.id)}>{x.disease.label}</a></h4>
            <div style={{ display: "grid", gap: 8, justifyItems: "end" }}><EvidenceBadge type="predicted" /><div className="sim"><span>score {x.score.toFixed(2)}</span><Bar value={x.score} /></div></div>
            <div className="why small muted">{x.novel ? "Novel: no shared gene or strong symptom link supports it." : "Also supported by other evidence in the atlas."} Scores are percentile ranks, not probabilities.</div>
          </div>))}</div>),
      cap: <>Source: GraphSAGE link prediction over the atlas graph · evidence: <b>predicted</b>.</> },
    where: { nav: "Where", headline: "Where it is found and studied.", sub: "Prevalence by region and the places trials recruit.",
      body: <>
        {p.prevalence?.length ? <div className="chips">{p.prevalence.map((x: J) => <span key={x.region} className="chip">{x.region}: {x.class}</span>)}</div> : <NotLoaded>Orphadata prevalence by region.</NotLoaded>}
        {p.site_stats.total_sites ? <p className="small" style={{ marginTop: 14 }}>{p.site_stats.total_sites} trial sites loaded: {p.site_stats.by_continent.map(([k, v]: [string, number]) => `${k} ${v}`).join(", ")}.</p> : <NotLoaded>saved trial sites. Use “Live research” for a current list by country.</NotLoaded>}
      </> },
    gaps: { nav: "Unknowns", headline: "What isn't known yet.", sub: "Gaps in the loaded data. An empty section means “not loaded”, never “none exist”.",
      body: <ul className="small" style={{ paddingLeft: "1.2em", margin: 0 }}>{a.gaps.map((g: string) => <li key={g} style={{ marginBottom: 8 }}>{g}</li>)}</ul> },
  };
  const order = ROLES[role].order;
  const pad = (i: number) => String(i + 1).padStart(2, "0");

  return (
    <>
      <div className="wrap">
        <nav className="crumbs" aria-label="Breadcrumb">
          <a href={href("explore", "clusters")}>Explore</a> › <a href={href("explore", "clusters", d.cluster)}>{shortLabel(d.cluster_info.label)}</a> › <span aria-current="page">{d.label}</span>
        </nav>
        <div className="d-head">
          <h1>{d.label}</h1>
          <div className="chips">
            <a className="chip tint" href={href("adapt", d.id)}>What can we adapt? →</a>
            <a className="chip tint" href={href("watch") + "?add=" + enc(d.id)}>Watch for new research →</a>
            <a className="chip" href={href("explore", "clusters", d.cluster)}><span className="dot" style={{ background: CLUSTER_VAR(d.cluster) }} />{shortLabel(d.cluster_info.label)}</a>
            {(d.genes ?? []).map((g: string) => <a key={g} className="chip tint" href={href("gene", g)}>{g}</a>)}
            {(d.xrefs ?? []).map((x: string) => {
              const [k, c] = x.split(":"); const url = k === "OMIM" ? `https://omim.org/entry/${c}` : k === "ORPHA" ? `https://www.orpha.net/en/disease/detail/${c}` : null;
              return url ? <a key={x} className="chip" href={url} target="_blank" rel="noreferrer">{x} <IconExt /></a> : <span key={x} className="chip">{x}</span>;
            })}
          </div>
        </div>
        <div className="d-hero">
          <PlainWords p={p} />
          <div className="card graphcard">
            <header><span>Neighbourhood</span><span>Drag · scroll to zoom · click to open</span></header>
            {graph && <ForceGraph nodes={graph.nodes} links={graph.links} center={d.id} label={`Network around ${d.label}`} onOpen={(n) => { if (n.type === "disease" && n.id !== d.id) go(href("disease", n.id)); else if (n.type === "gene") go(href("gene", n.label)); }} />}
            <div className="glegend">
              {(["observed", "electronic", "inferred", "predicted", "curated"] as EvKey[]).map((k) => <span key={k}><LineSample type={k} />{EVIDENCE[k].label}</span>)}
              <span className="fine" style={{ marginLeft: "auto" }}>● disease · ■ gene · ⬢ mechanism · ▲ group · ○ feature</span>
            </div>
            <div className="figcap" style={{ margin: 0, padding: "12px 16px 14px" }}>
              <b>FIG. 01</b> · Strongest connections of {d.label}. Line pattern = evidence type; thickness = confidence.
              <div><button type="button" className="toggle" aria-expanded={table} onClick={() => setTable(!table)}>{table ? "Hide data table ↑" : "Show data table ↓"}</button></div>
              {table && graph && (
                <div className="tscroll" style={{ marginTop: 12 }}>
                  <table className="data"><thead><tr><th>From</th><th>To</th><th>Evidence</th><th>Conf.</th></tr></thead>
                    <tbody>{graph.links.map((l, i) => <tr key={i}><td>{labelOf(l.source)}</td><td>{labelOf(l.target)}</td><td>{ev(l.evidence_type).label}</td><td>{Math.round(l.confidence * 100)}%</td></tr>)}</tbody></table>
                </div>
              )}
            </div>
          </div>
        </div>
        <p className="focus-note"><b>Viewing as {ROLES[role].label.toLowerCase()}.</b> {ROLES[role].focus} <span className="muted">Change this in the top bar.</span></p>
        <div className="callout" style={{ marginTop: 20 }}><div><b>Not a diagnosis.</b> This page shows research records and connections to help you prepare questions for a clinician or patient group. <a href={href("evidence")}>How to read the evidence labels</a>.</div></div>
      </div>

      <div className="subnav"><div className="wrap" aria-label="On this page" role="navigation">
        <span className="lbl">Section</span>
        {order.map((k, i) => <a key={k} href={`#${k}`} className={active === k ? "on" : ""} onClick={jump(k)} aria-current={active === k ? "location" : undefined}>{pad(i)} {defs[k].nav}</a>)}
      </div></div>

      <div className="wrap" style={{ marginTop: 8 }}>
        {order.map((k, i) => {
          const x = defs[k];
          return (
            <section className="dsec" id={k} key={k}>
              <div className="lhs"><p className="secno">{pad(i)} — {x.nav}</p><h2>{x.headline}</h2><p className="sub">{x.sub}</p></div>
              <div className="rhs">{x.body}{x.cap && <p className="figcap"><b>FIG. {pad(i)}</b> · {x.cap}</p>}</div>
            </section>
          );
        })}
      </div>
    </>
  );
}
