import { useCallback, useEffect, useState } from "react";
import { enc, get, J } from "../lib/api";
import { href } from "../lib/router";
import { ErrorBox, IconExt } from "../components/ui";

type Item = { id: string; label: string; lastChecked?: string };
const KEY = "atlas.watchlist.v1";
// The watchlist lives only in this browser (localStorage). Nothing about the visitor is stored on the server.
const load = (): Item[] => { try { return JSON.parse(localStorage.getItem(KEY) || "[]"); } catch { return []; } };
const save = (x: Item[]) => { try { localStorage.setItem(KEY, JSON.stringify(x)); } catch { /* private mode: list lasts for this visit only */ } };

export default function Watch({ add }: { add: string | null }) {
  const [list, setList] = useState<Item[]>(load);
  const [res, setRes] = useState<Record<string, { state: "loading" | "done" | "failed"; data?: J; error?: string }>>({});
  const [q, setQ] = useState(""); const [hits, setHits] = useState<J[]>([]);
  const upd = (x: Item[]) => { setList(x); save(x); };

  const check = useCallback(async (it: Item) => {
    setRes((r) => ({ ...r, [it.id]: { state: "loading" } }));
    try { const data = await get(`/disease/${enc(it.id)}/watch?days=90${it.lastChecked ? `&since=${it.lastChecked}` : ""}`, { fresh: true }); setRes((r) => ({ ...r, [it.id]: { state: "done", data } })); }
    catch (e) { setRes((r) => ({ ...r, [it.id]: { state: "failed", error: (e as Error).message } })); }
  }, []);

  useEffect(() => {  // arriving from a disease page with ?add=<id>
    if (!add || list.some((x) => x.id === add)) return;
    get(`/disease/${enc(add)}/connections`).then((r) => { const lab = r?.disease?.label; upd([...list, { id: add, label: lab ?? add }]); }, () => upd([...list, { id: add, label: add }]));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [add]);

  useEffect(() => {
    if (q.trim().length < 2) { setHits([]); return; }
    const t = setTimeout(() => get(`/search?q=${enc(q)}&types=disease`).then((r) => setHits((r.results ?? []).slice(0, 5)), () => setHits([])), 250);
    return () => clearTimeout(t);
  }, [q]);

  const markSeen = () => { const today = Object.values(res).find((r) => r.data)?.data?.checked_date; if (today) upd(list.map((x) => ({ ...x, lastChecked: today }))); };
  const totalNew = Object.values(res).reduce((a, r) => a + (r.data?.n_new ?? 0), 0);
  const checking = Object.values(res).some((r) => r.state === "loading");

  return (
    <div className="wrap">
      <p className="eyebrow">Research watch</p>
      <h1 style={{ fontSize: "2.4rem", maxWidth: "18ch" }}>What's new for the diseases you follow.</h1>
      <p className="lede" style={{ maxWidth: "62ch" }}>Pick diseases, then check ClinicalTrials.gov and PubMed for papers and trial updates from the last 90 days. “New” means new since you last pressed <i>Mark as seen</i>. Your list is kept in this browser only.</p>

      <div className="card" style={{ margin: "20px 0", maxWidth: 560 }}>
        <label className="fine" htmlFor="w-add">Add a disease</label>
        <input id="w-add" className="input" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Start typing a disease name" autoComplete="off" />
        {hits.length > 0 && <ul className="plainlist" style={{ margin: "8px 0 0", padding: 0, listStyle: "none" }}>{hits.map((h) => (
          <li key={h.id}><button type="button" className="starter" style={{ width: "100%", marginTop: 6 }} disabled={list.some((x) => x.id === h.id)} onClick={() => { upd([...list, { id: h.id, label: h.label }]); setQ(""); setHits([]); }}>{h.label}{list.some((x) => x.id === h.id) ? " (already watching)" : ""}</button></li>
        ))}</ul>}
      </div>

      {list.length === 0 ? <p className="muted">Nothing on your list yet. Search above, or open a disease and choose “Watch for new research”.</p> : (
        <>
          <div className="row" style={{ gap: 12, flexWrap: "wrap", marginBottom: 16 }}>
            <button className="btn" type="button" disabled={checking} onClick={() => list.forEach(check)}>{checking ? "Checking…" : "Check all now"}</button>
            <button className="btn ghost" type="button" onClick={markSeen} disabled={!Object.values(res).some((r) => r.data)}>Mark as seen</button>
            {Object.values(res).some((r) => r.data) && <span className="small" role="status">{totalNew} new since your last check.</span>}
          </div>
          <div className="stack">
            {list.map((it) => {
              const r = res[it.id], d = r?.data;
              const blocks: [string, J | undefined, string][] = d ? [["Papers", d.papers, "paper"], ["Trial updates", d.trials_updated, "trial"], ["Newly listed, not yet recruiting", d.upcoming_trials_updated, "trial"]] : [];
              return (
                <section key={it.id} className="card" aria-label={it.label}>
                  <div className="row" style={{ justifyContent: "space-between", gap: 10, flexWrap: "wrap" }}>
                    <h3 style={{ margin: 0 }}><a href={href("disease", it.id)}>{it.label}</a></h3>
                    <div className="row" style={{ gap: 8 }}>
                      <button className="chip" type="button" onClick={() => check(it)} disabled={r?.state === "loading"}>{r?.state === "loading" ? "Checking…" : "Check"}</button>
                      <button className="chip" type="button" onClick={() => { upd(list.filter((x) => x.id !== it.id)); setRes((x) => { const { [it.id]: _, ...rest } = x; return rest; }); }} aria-label={`Stop watching ${it.label}`}>Remove</button>
                    </div>
                  </div>
                  <p className="fine" style={{ margin: "6px 0" }}>{it.lastChecked ? `Last marked as seen ${it.lastChecked}.` : "Not marked as seen yet, so everything in the window counts as new."}{d && ` Checked ${d.checked_at}.`}</p>
                  {r?.state === "failed" && <ErrorBox error={`Couldn't check: ${r.error}. That doesn't mean nothing is new.`} />}
                  {d?.unreachable?.length > 0 && <p className="callout warn">Couldn't reach: {d.unreachable.map((k: string) => k.replace(/_/g, " ")).join(", ")}. That is not the same as nothing new.</p>}
                  {blocks.map(([title, b, kind]) => b?.ok && (
                    <div key={title} style={{ marginTop: 10 }}>
                      <h4 style={{ margin: "0 0 6px" }}>{title} <span className="muted" style={{ fontWeight: 400 }}>({b.items.length}{b.total != null && kind === "paper" ? ` of ${b.total}` : ""})</span></h4>
                      {b.items.length === 0 ? <p className="small muted">Nothing in the last {d.window_days} days.</p> : (
                        <ul className="card-list">{b.items.map((i: J) => (
                          <li key={i.pmid ?? i.nct} className="card-item">
                            <div className="ci-top"><b>{i.pmid ? `PMID ${i.pmid}` : i.nct}</b>{i.is_new ? <span className="evtag" style={{ color: "var(--ev-observed)", borderColor: "var(--ev-observed)" }}>new</span> : <span className="ci-meta" style={{ margin: 0 }}>seen before</span>}</div>
                            <div className="ci-title">{i.title}</div>
                            <div className="ci-meta">{i.journal ?? i.status}{" · "}{i.date ?? i.last_update}{i.date_precision && i.date_precision !== "day" ? ` (${i.date_precision} only)` : ""}</div>
                            <a href={i.url} target="_blank" rel="noreferrer noopener">Open <IconExt /></a>
                          </li>
                        ))}</ul>
                      )}
                    </div>
                  ))}
                </section>
              );
            })}
          </div>
        </>
      )}
      <p className="small muted" style={{ margin: "28px 0 48px", maxWidth: "64ch" }}>Records come live from ClinicalTrials.gov and PubMed and are not vetted by the atlas. Month-only dates count as the 1st, so a paper may show as “seen before” on the day it appears.</p>
    </div>
  );
}
