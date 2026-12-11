import { enc, J, useGet } from "../lib/api";
import { CLUSTER_VAR } from "../lib/evidence";
import { href } from "../lib/router";
import { shortLabel } from "../lib/util";
import Heatmap from "../components/Heatmap";
import { Bar, Dot, ErrorBox, Loading } from "../components/ui";
import ClusterView from "./ClusterView";
import PathTab from "./ExplorePath";
import PredictedTab from "./ExplorePredicted";
import MapTab from "./ExploreMap";

const TABS = [["clusters", "Cluster view"], ["mechanisms", "Scout by mechanism"], ["path", "Find a path"], ["predicted", "Predicted links"], ["map", "Disease map"]] as const;

function ClusterDetail({ id }: { id: string }) {
  const c = useGet<J>(`/clusters/${enc(id)}`);
  const m = useGet<J>(`/clusters/${enc(id)}/matrix`);
  const all = useGet<J[]>("/diseases");
  if (c.error) return <ErrorBox error={c.error} />;
  if (!c.data) return <Loading />;
  const d = c.data, by = new Map((all.data ?? []).map((x) => [x.label, x]));
  const color = CLUSTER_VAR(id);
  return (
    <div className="wrap" style={{ paddingTop: 36 }}>
      <nav className="crumbs"><a href={href("explore", "clusters")}>Cluster view</a> › <span>{shortLabel(d.label)}</span></nav>
      <div className="row" style={{ gap: 14, alignItems: "flex-start" }}>
        <span style={{ width: 8, alignSelf: "stretch", borderRadius: 4, background: color }} aria-hidden="true" />
        <div><p className="eyebrow" style={{ marginBottom: 8 }}>Mechanism group {id.replace("CL:", "")}</p><h1 style={{ fontSize: "clamp(1.9rem,4vw,3rem)" }}>{shortLabel(d.label)}</h1></div>
      </div>
      <p className="lede" style={{ margin: "20px 0 8px" }}>{d.size} diseases. Most common genes: {d.top_genes.join(", ")}.</p>

      <section className="dsec" style={{ paddingTop: 40 }}>
        <h2>Which features do they share?</h2>
        <p className="sub">Each row is a clinical feature recorded for at least two of the group's top diseases; each column is a disease. Features shared by some but not all are the ones that tell diseases apart.</p>
        {m.data ? <div className="card pad-s"><Heatmap data={m.data} cluster={id} /></div> : <Loading />}
      </section>

      <section className="dsec">
        <h2>Members, most central first</h2>
        <p className="sub">Centrality reflects how strongly a disease connects to others in the group.</p>
        <div className="card pad-s tscroll">
          <table className="data">
            <thead><tr><th>Disease</th><th>Genes</th><th>Features</th><th>Centrality</th></tr></thead>
            <tbody>
              {d.members.map((x: J) => { const r = by.get(x.label); return (
                <tr key={x.id}>
                  <td><a href={href("disease", x.id)}>{x.label}</a></td>
                  <td>{r?.genes.join(", ")}</td><td>{r?.n_phenotypes}</td>
                  <td style={{ minWidth: 130 }}><Bar value={x.centrality} max={100} color={color} /></td>
                </tr>
              ); })}
            </tbody>
          </table>
        </div>
      </section>

      <section className="dsec">
        <h2>Bridges to other groups</h2>
        <p className="sub">Diseases that look alike on symptoms but sit in different mechanism groups. Inferred from symptoms; the mechanism is unconfirmed.</p>
        {d.bridges.length === 0 && <p className="muted">None above the similarity threshold.</p>}
        {d.bridges.map((b: J) => {
          const a = by.get(b.from), z = by.get(b.to);
          return (
            <div className="conn" key={b.edge}>
              <div><h4>{a ? <a href={href("disease", a.id)}>{b.from}</a> : b.from} <span className="muted">↔</span> {z ? <a href={href("disease", z.id)}>{b.to}</a> : b.to}</h4>
                <div className="meta"><Dot cluster={b.to_cluster} />group {b.to_cluster.replace("CL:", "")}</div></div>
              <div className="sim"><span>similarity {b.score.toFixed(2)}</span><Bar value={b.score} max={0.8} /></div>
            </div>
          );
        })}
      </section>

      <section className="dsec">
        <h2>Patient groups</h2>
        <div className="grid g2" style={{ marginTop: 18 }}>
          {d.patient_groups.map((g: J) => (
            <div className="card" key={g.id}>
              <div className="row" style={{ justifyContent: "space-between", alignItems: "flex-start" }}><h4>{g.label}</h4>{!g.verified && <span className="tag warn">Unverified seed</span>}</div>
              <p className="small muted" style={{ margin: "8px 0 0" }}>Focuses on {g.shared_genes.join(", ")}</p>
              {g.url && <p style={{ margin: "10px 0 0" }}><a className="small" href={g.url} target="_blank" rel="noreferrer">{g.url.replace(/^https?:\/\//, "")}</a></p>}
            </div>
          ))}
        </div>
        {d.patient_groups.length === 0 && <p className="muted">No patient group is indexed for this group.</p>}
      </section>
    </div>
  );
}

function Mechanisms({ selected }: { selected: string | null }) {
  const mech = useGet<J[]>("/mechanisms");
  const id = selected ?? mech.data?.[0]?.id ?? null;
  const sc = useGet<J>(id ? `/mechanism/${enc(id)}/scout` : null);
  const meta = useGet<J>("/meta");
  if (!mech.data) return <Loading />;
  const noTrials = (meta.data?.sources_not_loaded ?? []).join(" ").includes("ClinicalTrials.gov");
  return (
    <div className="wrap" style={{ paddingTop: 40 }}>
      <p className="muted" style={{ maxWidth: "62ch", marginBottom: 22 }}>Pick a mechanism to see which groups of diseases share it, ranked by how much is known and how many patient communities exist. Useful for spotting research that could carry over from one disease to another.</p>
      <div className="chips" style={{ marginBottom: 32 }}>
        {mech.data.map((m) => <a key={m.id} href={`#/explore/mechanisms?m=${enc(m.id)}`} className={"chip" + (m.id === id ? " on" : "")}>{shortLabel(m.label).replace(/ degradation block| \(mucopolysaccharide\)/g, "")}</a>)}
      </div>
      {sc.loading && !sc.data && <Loading />}
      {sc.data && (
        <>
          <h2 style={{ marginBottom: 20 }}>{sc.data.mechanism.label}</h2>
          <div className="stack">
            {sc.data.clusters.map((r: J, i: number) => (
              <div className="card" key={r.cluster} style={{ borderLeft: `5px solid ${CLUSTER_VAR(r.cluster)}` }}>
                <div className="row" style={{ justifyContent: "space-between", alignItems: "baseline" }}>
                  <h3>#{i + 1} · <a href={href("explore", "clusters", r.cluster)}>{shortLabel(r.label)}</a></h3>
                  <span className="fine">{r.diseases.length} diseases · {r.patient_groups.length} patient groups · {r.trials} ingested trials</span>
                </div>
                <p className="small muted" style={{ margin: "8px 0 14px", fontFamily: "var(--f-ui)" }}>{r.rank_note}{!r.trials && noTrials ? " Trials: not loaded yet." : ""}</p>
                <div className="chips">{r.diseases.slice(0, 12).map((d: J) => <a key={d.id} className="chip sm" href={href("disease", d.id)}>{d.label}</a>)}{r.diseases.length > 12 && <span className="chip sm">+{r.diseases.length - 12} more</span>}</div>
              </div>
            ))}
          </div>
        </>
      )}
    </div>
  );
}

export default function Explore({ tab, id, query }: { tab: string; id?: string; query: URLSearchParams }) {
  const t = TABS.find(([k]) => k === tab)?.[0] ?? "clusters";
  return (
    <>
      <div className="band" style={{ borderBottom: "1px solid var(--rule)" }}>
        <div className="wrap page-head" style={{ paddingBottom: 0 }}>
          <p className="secno">Explore</p>
          <h1 style={{ fontSize: "clamp(2rem,4.4vw,3.2rem)" }}>See how diseases relate.</h1>
          <div className="tabs" style={{ marginTop: 28, borderBottom: 0 }} role="navigation" aria-label="Explore sections">
            {TABS.map(([k, l]) => <a key={k} href={href("explore", k)} aria-current={k === t ? "page" : undefined}>{l}</a>)}
          </div>
        </div>
      </div>
      {t === "clusters" && (id ? <ClusterDetail id={id} /> : <ClusterView />)}
      {t === "mechanisms" && <Mechanisms selected={query.get("m")} />}
      {t === "path" && <PathTab query={query} />}
      {t === "predicted" && <PredictedTab />}
      {t === "map" && <MapTab />}
    </>
  );
}
