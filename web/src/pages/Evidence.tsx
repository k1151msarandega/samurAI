import { useMemo, useState } from "react";
import { J, post, useGet } from "../lib/api";
import { EVIDENCE, EvKey, LineSample } from "../lib/evidence";
import { IconExt, Loading } from "../components/ui";

const STATUS_ORDER: Record<string, number> = { loaded: 0, partial: 1, not_loaded: 2 };

function Sources({ rows }: { rows: J[] }) {
  const [by, setBy] = useState<"name" | "status" | "layer">("status");
  const sorted = useMemo(() => [...rows].sort((a, b) => (by === "status" ? (STATUS_ORDER[a.status] ?? 3) - (STATUS_ORDER[b.status] ?? 3) || a.name.localeCompare(b.name) : String(a[by]).localeCompare(String(b[by])))), [rows, by]);
  const th = (k: "name" | "status" | "layer", l: string) => <th aria-sort={by === k ? "ascending" : undefined}><button type="button" onClick={() => setBy(k)}>{l} {by === k && "↓"}</button></th>;
  return (
    <div className="card pad-s tscroll">
      <table className="data">
        <thead><tr>{th("name", "Source")}{th("status", "Status")}{th("layer", "Layer")}<th>Method</th><th>Note</th></tr></thead>
        <tbody>
          {sorted.map((s) => (
            <tr key={s.id}>
              <td>{s.url ? <a href={s.url} target="_blank" rel="noreferrer">{s.name} <IconExt /></a> : s.name}</td>
              <td><span className={"chip sm" + (s.status === "loaded" ? " tint" : "")}>{String(s.status).replace(/_/g, " ")}</span></td>
              <td>{s.layer}</td><td>{s.method}</td><td className="muted">{s.note}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function PeerReview() {
  const [f, setF] = useState({ subject: "GBA1", relation: "causes", object: "Gaucher disease", evidence: "" });
  const [s, setS] = useState<{ loading: boolean; data: J | null; error: string | null }>({ loading: false, data: null, error: null });
  const run = () => { setS({ loading: true, data: null, error: null }); post("/peer-review", f).then((d) => setS({ loading: false, data: d, error: null }), (e) => setS({ loading: false, data: null, error: e.message })); };
  const set = (k: keyof typeof f) => (e: React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement>) => setF({ ...f, [k]: e.target.value });
  return (
    <details className="more">
      <summary>Peer-review a claim with several AI models</summary>
      <div className="card" style={{ marginTop: 14, maxWidth: 760 }}>
        <p className="small" style={{ marginTop: 0 }}>Each model reviews the claim independently against the evidence text you paste. “N-model verified” appears only for models that actually answered. Needs reviewer API keys on the server.</p>
        <div className="grid g3" style={{ marginBottom: 12 }}>
          <input className="input" aria-label="Subject" value={f.subject} onChange={set("subject")} />
          <input className="input" aria-label="Relation" value={f.relation} onChange={set("relation")} />
          <input className="input" aria-label="Object" value={f.object} onChange={set("object")} />
        </div>
        <textarea className="input" rows={4} aria-label="Evidence text" placeholder="Paste an abstract or the edge's evidence text" value={f.evidence} onChange={set("evidence")} />
        <p style={{ margin: "14px 0 0" }}><button className="btn" type="button" onClick={run} disabled={s.loading || !f.evidence.trim()}>{s.loading ? "Reviewing…" : "Run review"}</button></p>
        {s.error && <div className="callout warn" style={{ marginTop: 14 }}>{s.error}</div>}
        {s.data && (
          <div style={{ marginTop: 18 }}>
            <h4>{s.data.level} {s.data.accepted ? "verified" : "NOT verified"}</h4>
            <div className="grid g3" style={{ marginTop: 12 }}>{s.data.votes.map((v: J) => <div className="card pad-s" key={v.model}><b>{v.model}</b><p className="small" style={{ margin: "6px 0 0" }}><b>{v.verdict}</b> {v.reason}</p></div>)}</div>
          </div>
        )}
      </div>
    </details>
  );
}

export default function Evidence() {
  const meta = useGet<J>("/meta");
  if (!meta.data) return <Loading />;
  const m = meta.data;
  return (
    <>
      <div className="band" style={{ borderBottom: "1px solid var(--rule)" }}>
        <div className="wrap page-head">
          <p className="eyebrow">Evidence</p>
          <h1 style={{ fontSize: "clamp(2rem,4.4vw,3.2rem)" }}>How to read what you see here.</h1>
          <p>{m.notice}</p>
        </div>
      </div>

      <section className="section tight"><div className="wrap">
        <h2 style={{ marginBottom: 22 }}>Seven kinds of connection</h2>
        <div className="legend-list" style={{ maxWidth: 820 }}>
          {(Object.keys(EVIDENCE) as EvKey[]).map((k) => (
            <div key={k} className="legend-item">
              <span className="ev" style={{ ["--c" as string]: `var(--ev-${k})`, justifySelf: "start" }}><LineSample type={k} w={20} />{EVIDENCE[k].label}</span>
              <span>{EVIDENCE[k].hint} <span className="fine">({EVIDENCE[k].tier === "evidence" ? "evidence" : "hypothesis"})</span></span>
            </div>
          ))}
        </div>
        <p className="small muted" style={{ marginTop: 22, maxWidth: "62ch" }}>In graphs, line colour <em>and</em> pattern show the type: solid lines are evidence, dashed and dotted lines are hypotheses. Line thickness shows confidence.</p>
      </div></section>

      <section className="section band dark"><div className="wrap">
        <p className="eyebrow">Our commitments</p>
        <h2 style={{ marginBottom: 36 }}>What this atlas doesn't do</h2>
        <div className="commit">
          <div><h3>It doesn't diagnose.</h3><p>It cannot tell you what condition a person has.</p></div>
          <div><h3>It doesn't present guesses as facts.</h3><p>Computed and predicted links are labelled everywhere, with model accuracy beside them.</p></div>
          <div><h3>It doesn't fill gaps silently.</h3><p>Not loaded means not loaded, never an empty list that looks like “none exist”.</p></div>
          <div><h3>It doesn't claim verification it lacks.</h3><p>Patient groups and gene→mechanism assignments are team-curated and flagged as unverified until reviewed.</p></div>
        </div>
      </div></section>

      <section className="section tight"><div className="wrap">
        <h2 style={{ marginBottom: 8 }}>Sources</h2>
        <p className="muted" style={{ marginBottom: 22 }}>Loaded now: {m.sources_loaded.join("; ")}.</p>
        <Sources rows={m.sources} />
      </div></section>

      <section className="section tight band"><div className="wrap">
        <div className="split" style={{ gridTemplateColumns: "1fr 1fr" }}>
          <div><h2 style={{ marginBottom: 16 }}>Limitations</h2><ul className="small" style={{ paddingLeft: "1.2em" }}>{m.limitations.map((x: string) => <li key={x} style={{ marginBottom: 8 }}>{x}</li>)}</ul></div>
          <div><h2 style={{ marginBottom: 16 }}>Not loaded yet</h2><ul className="small" style={{ paddingLeft: "1.2em" }}>{m.sources_not_loaded.map((x: string) => <li key={x} style={{ marginBottom: 8 }}>{x}</li>)}</ul></div>
        </div>
        <div style={{ marginTop: 40 }}><PeerReview /></div>
      </div></section>
    </>
  );
}
