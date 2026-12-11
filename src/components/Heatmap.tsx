import { J } from "../lib/api";
import { href } from "../lib/router";
import { CLUSTER_VAR } from "../lib/evidence";

/** Phenotype x disease matrix. Fill strength = annotation confidence (computer-annotated entries are fainter than observed ones). */
export default function Heatmap({ data, cluster }: { data: J; cluster: string }) {
  const color = CLUSTER_VAR(cluster);
  return (
    <div>
      <div className="tscroll">
        <table className="heat" aria-label="Clinical features recorded for each disease in this group">
          <thead>
            <tr>
              <th />
              {data.members.map((m: J) => (
                <th key={m.id} className="colh" scope="col"><a href={href("disease", m.id)} title={m.label}>{m.label}</a></th>
              ))}
            </tr>
          </thead>
          <tbody>
            {data.features.map((f: J) => (
              <tr key={f.hpo}>
                <th scope="row" className="rowh" title={`${f.name} (${f.hpo}) · recorded for ${f.coverage} of ${data.members.length} diseases`}>{f.name}</th>
                {data.members.map((m: J) => {
                  const c = data.cells[m.id]?.[f.hpo];
                  return c
                    ? <td key={m.id} className="has" style={{ ["--c" as string]: color, ["--a" as string]: 0.3 + 0.7 * c.c }} title={`${m.label}: ${f.name} · ${c.t} · confidence ${Math.round(c.c * 100)}%`}><span className="sr">recorded</span></td>
                    : <td key={m.id} title={`${m.label}: not recorded`}><span className="sr">not recorded</span></td>;
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="scale" style={{ marginTop: 14 }}>
        <span>Recorded:</span>
        {[["Computer-annotated", 0.4], ["Moderate", 0.65], ["Observed / curated", 0.9]].map(([l, a]) => (
          <span key={String(l)}><i style={{ background: `color-mix(in srgb, ${color} ${(0.3 + 0.7 * (a as number)) * 100}%, var(--paper))` }} />{l}</span>
        ))}
        <span><i style={{ background: "color-mix(in srgb, var(--ink) 6%, transparent)" }} />Not recorded (not the same as absent)</span>
      </p>
    </div>
  );
}
