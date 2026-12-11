import { useState } from "react";
import { get, J, useGet } from "../lib/api";
import { EVIDENCE, EvKey, EvidenceBadge, LineSample, evColor } from "../lib/evidence";
import { href } from "../lib/router";
import { Dot, ErrorBox, IconExt, Loading } from "../components/ui";

type Live = { state: "idle" | "loading" | "done" | "failed"; data?: J; error?: string };

/** "What can we adapt?" Rows are related diseases; the left stripe and badge are the evidence type of the LINK, so a weak link never looks strong.
 *  Live trial and paper counts are fetched on request from ClinicalTrials.gov and PubMed. */
export default function Adapt({ id }: { id?: string }) {
  const s = useGet<J>(id ? `/disease/${encodeURIComponent(id)}/adapt` : null);
  const [live, setLive] = useState<Record<string, Live>>({});
  const [only, setOnly] = useState<"all" | "evidence" | "hypothesis">("all");
  if (!id) return <div className="wrap"><p>Pick a disease first.</p></div>;
  if (s.loading) return <Loading />;
  if (s.error || !s.data) return <div className="wrap"><ErrorBox error={s.error ?? "Not found"} /></div>;
  const d = s.data, rows: J[] = d.rows.filter((r: J) => only === "all" || EVIDENCE[r.link.evidence_type as EvKey]?.tier === only);

  const checkLive = async () => {
    const ids: string[] = d.rows.map((r: J) => r.disease.id);
    setLive(Object.fromEntries(ids.map((i) => [i, { state: "loading" } as Live])));
    await Promise.all(ids.map(async (i) => {
      try { const data = await get(`/disease/${encodeURIComponent(i)}/live`, { fresh: true }); setLive((x) => ({ ...x, [i]: { state: "done", data } })); }
      catch (e) { setLive((x) => ({ ...x, [i]: { state: "failed", error: (e as Error).message } })); }
    }));
  };
  const busy = Object.values(live).some((l) => l.state === "loading");

  return (
    <div className="wrap">
      <nav className="crumbs" aria-label="Breadcrumb"><a href={href("disease", id)}>{d.disease.label}</a> › <span aria-current="page">What can we adapt?</span></nav>
      <p className="eyebrow">Reuse map</p>
      <h1 style={{ fontSize: "2.4rem", maxWidth: "20ch" }}>What could {d.disease.label} borrow?</h1>
      <p className="lede" style={{ maxWidth: "64ch" }}>Each row is a related disease. The coloured edge shows how well supported the link is. Solid colours are evidence; hatched ones are hypotheses.</p>
      <p className="callout warn" style={{ maxWidth: "70ch" }}>{d.caveat}</p>

      <div className="row" style={{ gap: 14, flexWrap: "wrap", margin: "18px 0" }}>
        <div className="seg" role="group" aria-label="Filter by link type">
          <button type="button" aria-pressed={only === "all"} onClick={() => setOnly("all")}>All links</button>
          <button type="button" aria-pressed={only === "evidence"} onClick={() => setOnly("evidence")}>Evidence only</button>
          <button type="button" aria-pressed={only === "hypothesis"} onClick={() => setOnly("hypothesis")}>Hypotheses only</button>
        </div>
        <button type="button" className="btn" onClick={checkLive} disabled={busy}>{busy ? "Checking…" : "Check live trials and papers"}</button>
      </div>
      <div className="legend-inline" aria-label="Evidence key">
        {(Object.keys(EVIDENCE) as EvKey[]).map((k) => <span key={k} className="ev" style={{ ["--c" as string]: `var(--ev-${k})` }}><LineSample type={k} w={18} />{EVIDENCE[k].label}</span>)}
      </div>
      {d.gaps.map((g: string, i: number) => <p key={i} className="callout warn">{g}</p>)}

      <div className="adapt-grid">
        {rows.map((r: J) => {
          const l = live[r.disease.id];
          return (
            <article key={r.disease.id} className="adapt-row" style={{ ["--stripe" as string]: evColor(r.link.evidence_type) }} data-tier={EVIDENCE[r.link.evidence_type as EvKey]?.tier}>
              <header>
                <h3><Dot cluster={r.disease.cluster} /> <a href={href("disease", r.disease.id)}>{r.disease.label}</a></h3>
                <EvidenceBadge type={r.link.evidence_type} conf={r.link.confidence ?? undefined} />
              </header>
              <p className="small" style={{ margin: "4px 0 10px" }}>{r.link.explanation}</p>
              <dl className="adapt-facts">
                {r.shared_genes.length > 0 && <><dt>Shared gene</dt><dd>{r.shared_genes.join(", ")}{r.same_gene_different_variants && " (different variants, so findings may not transfer)"}</dd></>}
                {r.shared_mechanisms.length > 0 && <><dt>Shared mechanism</dt><dd>{r.shared_mechanisms.join("; ")}</dd></>}
                {r.n_shared_features > 0 && <><dt>Shared features</dt><dd>{r.n_shared_features}</dd></>}
                <dt>Patient groups here</dt>
                <dd>{r.new_groups.length ? r.new_groups.map((g: J) => <span key={g.id}><a href={g.url} target="_blank" rel="noreferrer noopener">{g.label} <IconExt /></a>{!g.verified && <span className="tag warn" style={{ marginLeft: 6 }}>unverified seed</span>} </span>) : <span className="muted">none indexed that aren't already linked to your disease</span>}</dd>
                <dt>Saved records</dt>
                <dd>{r.saved_assets.trials + r.saved_assets.papers + r.saved_assets.grants === 0 ? <span className="muted">none loaded (not the same as none exist)</span> : `${r.saved_assets.trials} trials, ${r.saved_assets.papers} papers, ${r.saved_assets.grants} grants`}</dd>
                <dt>Live check</dt>
                <dd>
                  {!l && <span className="muted">not checked yet</span>}
                  {l?.state === "loading" && "Checking…"}
                  {l?.state === "failed" && <span className="muted">couldn't reach the live sources ({l.error}); that's not the same as none</span>}
                  {l?.state === "done" && (
                    <span>
                      {l.data.trials?.ok ? `${l.data.trials.total ?? l.data.trials.items?.length ?? 0} active trials` : "trial source unreachable"}
                      {" · "}{l.data.papers?.ok ? `${l.data.papers.total ?? l.data.papers.items?.length ?? 0} papers` : "paper source unreachable"}
                      {" · "}<a href={href("disease", r.disease.id)}>open to read them</a>
                    </span>
                  )}
                </dd>
              </dl>
            </article>
          );
        })}
        {rows.length === 0 && <p className="muted">Nothing matches this filter.</p>}
      </div>
    </div>
  );
}
