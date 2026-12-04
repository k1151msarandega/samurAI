import { useState } from "react";
import { enc, J, useGet } from "../lib/api";
import { EvidenceBadge } from "../lib/evidence";
import { href } from "../lib/router";
import { Loading } from "../components/ui";

function Picker({ label, value, onChange, list }: { label: string; value: string; onChange: (v: string) => void; list: J[] }) {
  const groups = new Map<string, J[]>();
  list.forEach((d) => { const k = d.cluster ?? "other"; groups.set(k, [...(groups.get(k) ?? []), d]); });
  return (
    <label className="fine" style={{ display: "block" }}>{label}
      <select className="input" style={{ marginTop: 6 }} value={value} onChange={(e) => onChange(e.target.value)}>
        {[...groups.entries()].sort().map(([k, ds]) => (
          <optgroup key={k} label={`Group ${k.replace("CL:", "")}`}>{ds.map((d) => <option key={d.id} value={d.id}>{d.label}</option>)}</optgroup>
        ))}
      </select>
    </label>
  );
}

export default function PathTab({ query }: { query: URLSearchParams }) {
  const all = useGet<J[]>("/diseases");
  const list = (all.data ?? []).slice().sort((a, b) => a.label.localeCompare(b.label));
  const park = list.find((d) => /Parkinson/i.test(d.label))?.id;
  const [src, setSrc] = useState(query.get("from") ?? "");
  const [dst, setDst] = useState(query.get("to") ?? "");
  const s = src || list[0]?.id || "", t = dst || park || list[1]?.id || "";
  const r = useGet<J>(s && t ? `/path?src=${enc(s)}&dst=${enc(t)}` : null);
  if (!all.data) return <Loading />;
  const d = r.data;
  return (
    <div className="wrap" style={{ paddingTop: 40 }}>
      <p className="muted" style={{ maxWidth: "62ch", marginBottom: 24 }}>Pick two diseases to see the shortest chain of recorded evidence linking them. Each step is a real annotation, but a long chain on its own is weak evidence that two conditions are related.</p>
      <div className="grid g2" style={{ maxWidth: 820, marginBottom: 36 }}>
        <Picker label="From" value={s} onChange={setSrc} list={list} />
        <Picker label="To" value={t} onChange={setDst} list={list} />
      </div>
      {r.loading && !d && <Loading />}
      {r.error && <div className="callout warn">{r.error}</div>}
      {d && !d.supported && <div className="callout warn"><div><b>No supported route</b> in the loaded evidence. {d.explanation}</div></div>}
      {d?.supported && (
        <>
          {d.strength === "weak" && <div className="callout warn"><div><b>Weak route: probably coincidence, not a real relationship.</b> Each step is a real annotation, but the chain as a whole is not evidence these conditions are related.{d.strength_reasons?.length ? " " + d.strength_reasons.join("; ") + "." : ""}</div></div>}
          {d.strength === "moderate" && <div className="callout"><div><b>Moderate route:</b> a hypothesis worth checking, not a finding.{d.strength_reasons?.length ? " " + d.strength_reasons.join("; ") + "." : ""}</div></div>}
          {d.strength === "strong" && <div className="callout good"><div><b>Short route through a shared gene or mechanism.</b> Still a lead to verify with a clinician or researcher, not a conclusion.</div></div>}
          <div className="route" style={{ margin: "32px 0" }}>
            {d.nodes.map((n: J, i: number) => (
              <span key={n.id} className="row" style={{ gap: 10 }}>
                {n.type === "disease" ? <a className="node" href={href("disease", n.id)}>{n.label}</a> : <span className="node" style={{ background: "var(--green-tint)" }}>{n.label}<small className="fine"> · {n.type}</small></span>}
                {i < d.nodes.length - 1 && <span className="arrow" aria-hidden="true">→</span>}
              </span>
            ))}
          </div>
          <div className="stack">
            {d.edges.map((e: J) => (
              <div className="card pad-s" key={e.id}>
                <div className="row" style={{ marginBottom: 8 }}><EvidenceBadge type={e.evidence_type} conf={e.confidence} /><span className="fine">{e.type.replace(/_/g, " ")}</span></div>
                <p className="small" style={{ margin: 0 }}>{e.explanation}</p>
              </div>
            ))}
          </div>
        </>
      )}
    </div>
  );
}
