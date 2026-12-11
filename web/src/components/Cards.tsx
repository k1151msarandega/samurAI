import { IconExt } from "./ui";
import { href } from "../lib/router";

/* eslint-disable @typescript-eslint/no-explicit-any */
export type Card = any;

const EV = (t: string) => `var(--ev-${t}, var(--ink-3))`;

export function EvTag({ type }: { type: string }) {
  return <span className="evtag" style={{ color: EV(type), borderColor: EV(type) }}>{type.replace("_", " ")}</span>;
}

function One({ c }: { c: Card }) {
  if (c.kind === "trial") return (
    <li className="card-item">
      <div className="ci-top"><b>{c.nct}</b><span className="evtag" style={{ color: "var(--ev-observed)", borderColor: "var(--ev-observed)" }}>{c.upcoming ? "not yet recruiting" : String(c.status || "active").toLowerCase().replace(/_/g, " ")}</span></div>
      <div className="ci-title">{c.title}</div>
      <div className="ci-meta">{c.phase ? `Phase ${String(c.phase).replace("PHASE", "").replace(/,/g, "/")} · ` : ""}{c.countries?.length ? `Countries: ${c.countries.slice(0, 5).join(", ")}${c.countries.length > 5 ? ` +${c.countries.length - 5}` : ""}` : "Countries not listed"}</div>
      <a href={c.url} target="_blank" rel="noreferrer noopener">Open on ClinicalTrials.gov <IconExt /></a>
    </li>
  );
  if (c.kind === "paper") return (
    <li className="card-item">
      <div className="ci-top"><b>PMID {c.pmid}</b><span className="ci-meta" style={{ margin: 0 }}>{c.date}</span></div>
      <div className="ci-title">{c.title}</div>
      <div className="ci-meta">{c.journal}</div>
      <a href={c.url} target="_blank" rel="noreferrer noopener">Open on PubMed <IconExt /></a>
    </li>
  );
  if (c.kind === "disease") return (
    <li className="card-item">
      <div className="ci-top"><b>{c.label}</b><span className="ci-meta" style={{ margin: 0 }}>{c.n_phenotypes} recorded features</span></div>
      {c.genes?.length > 0 && <div className="ci-meta">Gene{c.genes.length > 1 ? "s" : ""}: {c.genes.join(", ")}</div>}
      {c.cluster && <div className="ci-meta">Group: {c.cluster}</div>}
      {c.groups?.length > 0 && <div className="ci-meta">Patient groups (unverified seed): {c.groups.join(", ")}</div>}
      <a href={href("disease", c.id)}>Open {c.label}</a>
    </li>
  );
  if (c.kind === "gene") return (
    <li className="card-item">
      <div className="ci-top"><b>{c.symbol}</b></div>
      {c.loaded ? <div className="ci-meta">{c.protein || "Protein data loaded"}</div> : <div className="ci-meta">{c.note || "Protein data not loaded for this gene."}</div>}
      {c.alphafold_url && <a href={c.alphafold_url} target="_blank" rel="noreferrer noopener">AlphaFold structure (external) <IconExt /></a>}
      <a href={href("gene", c.symbol)}>Open gene page</a>
    </li>
  );
  if (c.kind === "connection") return (
    <li className="card-item">
      <div className="ci-top"><b>{c.disease}</b><EvTag type={c.evidence_type} /></div>
      <div className="ci-meta">Confidence {Math.round((c.confidence ?? 0) * 100)}%</div>
      <div className="ci-title" style={{ fontWeight: 400 }}>{c.why}</div>
      <a href={href("disease", c.id)}>Open {c.disease}</a>
    </li>
  );
  if (c.kind === "bridge") return (
    <li className="card-item">
      <div className="ci-top"><b>{c.from} ↔ {c.to}</b><EvTag type={c.evidence_type} /></div>
      <div className="ci-meta">Symptom similarity {c.similarity}. A hypothesis, mechanism unconfirmed.</div>
    </li>
  );
  return null;
}

const TITLES: Record<string, string> = { disease: "From the atlas", gene: "Gene", trial: "Trials found live", paper: "Recent papers", connection: "Connections from the atlas", bridge: "Cross-group bridges" };

/** Cards come from tool results, not from the model's text, so they can't show an invented trial or link. */
export default function Cards({ cards }: { cards: Card[] }) {
  const kinds = ["disease", "gene", "trial", "paper", "connection", "bridge"].filter((k) => cards.some((c) => c.kind === k));
  if (!kinds.length) return null;
  return (
    <div className="cards">
      {kinds.map((k) => (
        <section key={k} aria-label={TITLES[k]}>
          <p className="fine" style={{ margin: "0 0 6px" }}>{TITLES[k]} <span className="muted">(from the tools, not the AI's wording)</span></p>
          <ul className="card-list">{cards.filter((c) => c.kind === k).map((c, i) => <One key={i} c={c} />)}</ul>
        </section>
      ))}
    </div>
  );
}
