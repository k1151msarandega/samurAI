import { enc, J, useGet } from "../lib/api";
import { EVIDENCE, EvKey, LineSample } from "../lib/evidence";
import { href } from "../lib/router";
import { ROLES, ROLE_KEYS, setRole, useRole } from "../lib/persona";
import { shortLabel } from "../lib/util";
import SearchBox from "../components/SearchBox";

const TRY = ["Gaucher disease", "Pompe disease", "GBA1", "enlarged spleen and bone pain"];

export default function Home() {
  const meta = useGet<J>("/meta");
  const cl = useGet<J[]>("/clusters");
  const role = useRole();
  const c = meta.data?.counts;
  const total = (cl.data ?? []).reduce((a, x) => a + x.size, 0) || 1;

  return (
    <>
      <section className="hero">
        <div className="wrap">
          <p className="secno">00 — Search</p>
          <h1>Find where a rare disease connects.</h1>
          <p className="lede" style={{ margin: "24px 0 32px" }}>One search for a disease, a gene or a symptom. Every connection shows its source, how sure we are, and what could change that.</p>
          <SearchBox variant="hero" />
          <div className="try"><span>Try</span>{TRY.map((t) => <a key={t} className="chip sm" href={`#/search?q=${enc(t)}`}>{t}</a>)}</div>
        </div>
      </section>

      <section className="section">
        <div className="wrap">
          <p className="secno">01 — Three questions</p>
          <h2 style={{ marginBottom: 28, maxWidth: "22ch" }}>Built to answer what a patient group has to ask.</h2>
          <div className="q-list">
            <a className="q" href={href("explore", "clusters")}><span className="n">Q1</span><div><h3>Who shares our disease characteristics?</h3><p>Diseases are compared by mechanism and symptoms, not by name, so differently named conditions can sit side by side.</p></div><span className="go">Cluster view →</span></a>
            <a className="q" href={href("explore", "mechanisms")}><span className="n">Q2</span><div><h3>What useful work already exists?</h3><p>Pick a mechanism to see which groups of diseases share it, and the patient communities and trials around them.</p></div><span className="go">Scout by mechanism →</span></a>
            <a className="q" href={href("disease", "MONDO:0009265")}><span className="n">Q3</span><div><h3>What should we do together next?</h3><p>Each disease page ends in leads you could act on this week, or an honest account of what is not known yet.</p></div><span className="go">See an example →</span></a>
          </div>
        </div>
      </section>

      <section className="section">
        <div className="wrap">
          <p className="secno">02 — Viewing as</p>
          <h2 style={{ marginBottom: 28, maxWidth: "22ch" }}>The same evidence, in the order you need it.</h2>
          <div className="roles" role="group" aria-label="Viewing as">
            {ROLE_KEYS.map((k) => (
              <button key={k} type="button" className="role" aria-pressed={role === k} onClick={() => setRole(k)}><b>{ROLES[k].label}</b><span>{ROLES[k].blurb}</span></button>
            ))}
          </div>
          <p className="focus-note"><b>{ROLES[role].label}.</b> {ROLES[role].focus} You can switch any time from the top bar.</p>
        </div>
      </section>

      <section className="section">
        <div className="wrap">
          <p className="secno">03 — What's in it</p>
          <div className="stat-row" style={{ marginBottom: 40 }}>
            <div className="stat"><b>{c?.diseases ?? "–"}</b><span>lysosomal storage diseases</span></div>
            <div className="stat"><b>{meta.data ? meta.data.counts.nodes - meta.data.counts.diseases : "–"}</b><span>genes, features, mechanisms and groups</span></div>
            <div className="stat"><b>{c?.edges?.toLocaleString() ?? "–"}</b><span>labelled connections</span></div>
            <div className="stat"><b>{cl.data?.length ?? "–"}</b><span>mechanism groups</span></div>
          </div>
          {cl.data && (
            <figure style={{ margin: 0 }}>
              <div className="stack-bar" role="list" aria-label="Diseases per mechanism group">
                {cl.data.map((x) => <a key={x.id} role="listitem" href={href("explore", "clusters", x.id)} style={{ ["--c" as string]: `var(--cl${x.id.replace("CL:", "")})`, flex: x.size / total }} title={`${shortLabel(x.label)} · ${x.size}`} aria-label={`${shortLabel(x.label)}, ${x.size} diseases`} />)}
              </div>
              <figcaption className="figcap"><b>FIG. 01</b> · Diseases per mechanism group. Click a segment to open the group. Source: HPO {meta.data?.hpo_release}, curated gene-to-mechanism assignments (flagged unverified).</figcaption>
            </figure>
          )}
        </div>
      </section>

      <section className="section">
        <div className="wrap">
          <p className="secno">04 — How to read a connection</p>
          <h2 style={{ marginBottom: 28, maxWidth: "22ch" }}>Solid lines are evidence. Dashed lines are hypotheses.</h2>
          <div className="legend-list" style={{ maxWidth: 760 }}>
            {(Object.keys(EVIDENCE) as EvKey[]).map((k) => (
              <div key={k} className="legend-item">
                <span className="ev" style={{ ["--c" as string]: `var(--ev-${k})`, justifySelf: "start" }}><LineSample type={k} w={20} />{EVIDENCE[k].label}</span>
                <span>{EVIDENCE[k].hint}</span>
              </div>
            ))}
          </div>
          <p className="small muted" style={{ marginTop: 24, maxWidth: "62ch" }}>This is health information, not a diagnosis. <a href={href("evidence")}>Sources, limits and what isn't loaded yet</a>.</p>
        </div>
      </section>
    </>
  );
}
