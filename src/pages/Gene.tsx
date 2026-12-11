import { useState } from "react";
import { enc, get, J, useGet } from "../lib/api";
import { href } from "../lib/router";
import { Dot, IconExt, Loading } from "../components/ui";

export default function Gene({ symbol }: { symbol?: string }) {
  const all = useGet<J[]>("/diseases");
  const [ot, setOt] = useState<{ loading: boolean; data: J | null; error: string | null }>({ loading: false, data: null, error: null });
  if (!all.data) return <Loading />;
  const sym = (symbol ?? "").toUpperCase();
  const ds = all.data.filter((d) => d.genes.some((g: string) => g.toUpperCase() === sym));
  const lookup = () => { setOt({ loading: true, data: null, error: null }); get(`/target/${enc(sym)}`, { fresh: true }).then((d) => setOt({ loading: false, data: d, error: null }), (e) => setOt({ loading: false, data: null, error: e.message })); };
  const r = ot.data;
  return (
    <div className="wrap" style={{ paddingTop: 56 }}>
      <nav className="crumbs"><a href={href("explore")}>Explore</a> › <span>Gene</span></nav>
      <p className="eyebrow">Gene</p>
      <h1 style={{ marginBottom: 24 }}>{sym}</h1>
      <h2 style={{ fontSize: "1.5rem", marginBottom: 12 }}>Diseases linked to this gene in the atlas</h2>
      {ds.length === 0 && <p className="muted">No disease in this slice has this gene.</p>}
      {ds.map((d) => <div className="conn" key={d.id}><h4><a href={href("disease", d.id)}>{d.label}</a></h4><span className="meta"><Dot cluster={d.cluster} />{d.n_phenotypes} features</span></div>)}

      <h2 style={{ fontSize: "1.5rem", margin: "48px 0 12px" }}>Live Open Targets check</h2>
      <div className="card">
        <p className="small" style={{ marginTop: 0 }}>Looks the gene up in Open Targets right now: how druggable it appears and which drugs or candidates exist. A drug acting on a gene is not evidence it helps a specific disease.</p>
        <button className="btn" type="button" onClick={lookup} disabled={ot.loading}>{ot.loading ? "Looking up…" : "Look up now"}</button>
        {ot.error && <div className="callout warn" style={{ marginTop: 16 }}>Open Targets did not answer: {ot.error}</div>}
        {r && !r.found && <div className="callout warn" style={{ marginTop: 16 }}>{r.symbol} was not found in Open Targets.</div>}
        {r?.found && (
          <div style={{ marginTop: 18 }}>
            <h4>{r.name}</h4>
            <p className="small" style={{ margin: "8px 0" }}><b>Tractability:</b> {(r.tractability ?? []).map((t: J) => `${t.modality}: ${t.label}`).join(", ") || "none flagged"}</p>
            <p className="small" style={{ margin: "0 0 12px" }}><b>Known drugs or candidates:</b> {r.drugs?.count ?? 0}</p>
            <a className="chip sm" href={r.url} target="_blank" rel="noreferrer">Open Targets <IconExt /></a>
          </div>
        )}
      </div>
    </div>
  );
}
