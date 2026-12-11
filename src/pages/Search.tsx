import { enc, J, useGet } from "../lib/api";
import { href } from "../lib/router";
import { Dot, Loading } from "../components/ui";
import SearchBox from "../components/SearchBox";

export default function Search({ q }: { q: string }) {
  const names = useGet<J>(q ? `/search?q=${enc(q)}&limit=12` : null);
  const sym = useGet<J>(q ? `/search/symptoms?q=${enc(q)}&limit=12` : null);
  const hits: J[] = names.data?.results ?? [];
  const dis = hits.filter((h) => h.type === "disease"), genes = hits.filter((h) => h.type === "gene"), mechs = hits.filter((h) => h.type === "mechanism");
  const s = sym.data;
  const dym: J | null = names.data?.did_you_mean ?? null;
  const loading = names.loading || sym.loading;

  return (
    <div className="wrap" style={{ paddingTop: 56 }}>
      <p className="eyebrow">Search</p>
      <h1 style={{ fontSize: "clamp(1.9rem,4vw,3rem)", marginBottom: 28 }}>{q ? <>Results for “{q}”</> : "Search the atlas"}</h1>
      <div style={{ marginBottom: 40 }}><SearchBox variant="hero" initial={q} key={q} /></div>
      {loading && <Loading label="Searching…" />}

      {!loading && q && dis.length + genes.length + mechs.length > 0 && (
        <section style={{ marginBottom: 48 }}>
          <h2 style={{ fontSize: "1.5rem", marginBottom: 18 }}>Matches by name</h2>
          {dis.map((r) => (
            <div className="conn" key={r.id}>
              <h4><a href={href("disease", r.id)}>{r.label}</a></h4>
              <span className="meta"><Dot cluster={r.cluster} />{r.matched_on === "alias" ? `also called “${r.matched_text}”` : "disease"}</span>
            </div>
          ))}
          {genes.map((r) => (
            <div className="conn" key={r.id}><h4><a href={href("gene", r.label)}>{r.label}</a></h4><span className="meta">gene</span></div>
          ))}
          {mechs.map((r) => (
            <div className="conn" key={r.id}><h4><a href={`#/explore/mechanisms?m=${enc(r.id)}`}>{r.label}</a></h4><span className="meta">mechanism group</span></div>
          ))}
        </section>
      )}

      {!loading && dym && (
        <section style={{ marginBottom: 40 }}>
          <div className="callout" style={{ margin: "0 0 18px" }}><div><b>Did you mean “{dym.corrected}”?</b> Nothing matched “{q}” exactly, so these are results for the corrected spelling.</div></div>
          {dym.results.map((r: J) => (
            <div className="conn" key={r.id}>
              <h4><a href={r.type === "gene" ? href("gene", r.label) : r.type === "mechanism" ? `#/explore/mechanisms?m=${enc(r.id)}` : href("disease", r.id)}>{r.label}</a></h4>
              <span className="meta"><Dot cluster={r.cluster} />{r.type}</span>
            </div>
          ))}
        </section>
      )}

      {!loading && s && s.diseases?.length > 0 && (
        <section>
          <h2 style={{ fontSize: "1.5rem", marginBottom: 8 }}>Conditions whose records mention these features</h2>
          <div className="callout" style={{ margin: "14px 0 18px" }}><div><b>Not a diagnosis.</b> {s.notice}</div></div>
          {s.matched_phenotypes?.length > 0 && <p className="small muted" style={{ fontFamily: "var(--f-ui)" }}>Matched features: {s.matched_phenotypes.map((p: J) => p.label).join(", ")}</p>}
          {s.diseases.map((d: J) => (
            <div className="conn" key={d.id}>
              <div>
                <h4><a href={href("disease", d.id)}>{d.label}</a></h4>
                <div className="meta"><Dot cluster={d.cluster} /><span>mentions: {d.matched_features.join(", ")}</span></div>
              </div>
            </div>
          ))}
          <p style={{ marginTop: 28 }}><a className="btn" href={`#/ask?q=${enc(q)}`}>Describe it in a conversation to narrow it down</a></p>
        </section>
      )}

      {!loading && q && dis.length + genes.length + mechs.length === 0 && !(s?.diseases?.length) && !dym && (
        <div className="card">
          <h3 style={{ marginBottom: 8 }}>Nothing in this atlas matches “{q}”.</h3>
          <p className="muted" style={{ marginBottom: 14 }}>That doesn't mean the condition doesn't exist: only the lysosomal storage diseases are loaded. Try different wording, or ask a clinician, NORD or Orphanet about related conditions.</p>
          <a className="btn ghost" href={`#/ask?q=${enc(q)}`}>Ask the assistant to rephrase it</a>
        </div>
      )}
    </div>
  );
}
