"""Rare Disease Atlas UI (Solara). Run: solara run ui/app.py
Reads the engine in-process (atlas.store.Atlas): every number on screen comes from data/graph.json or a live call that says so.
Nothing here is hand-written data."""
import os, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import plotly.graph_objects as go
import solara
import solara.lab
import pandas as pd

from atlas.store import Atlas
from atlas.sources import SOURCES
from atlas import regions

A = Atlas(os.getenv("ATLAS_GRAPH", ROOT / "data/graph.json"))
META = A.meta

EVIDENCE = {
    "observed": ("Observed", "#047857", "seen in clinical or lab data"),
    "curated": ("Curated", "#0369a1", "from expert-curated knowledge"),
    "electronic": ("Computer-annotated", "#4338ca", "automatic annotation, not hand-checked"),
    "inferred": ("Inferred", "#b45309", "worked out by the atlas, a hypothesis"),
    "text_matched": ("Keyword match", "#475569", "found by keyword search, not confirmed"),
    "extracted": ("AI-extracted, unreviewed", "#be123c", "read from a paper by AI, not checked by a person"),
    "predicted": ("Predicted by a graph neural network", "#0e7490", "a model's guess, not evidence"),
}
CLUSTER_COL = {"CL:1": "#3B82F6", "CL:2": "#8B5CF6", "CL:3": "#10B981", "CL:4": "#F59E0B", "CL:5": "#EC4899", "CL:6": "#06B6D4", "CL:7": "#84CC16", "CL:8": "#EF4444"}

view = solara.reactive("Chat")
disease_id = solara.reactive("")
country = solara.reactive("")
VIEWS = ["Chat", "Home", "Disease", "Clusters", "Scout", "Path", "Peer review", "Sources"]
DISEASES = sorted((n for n in A.nodes.values() if n["type"] == "disease"), key=lambda n: n["label"].lower())
DLAB = {n["id"]: n["label"] for n in DISEASES}


def open_disease(did):
    disease_id.value = did
    view.value = "Disease"


def badge(et, conf=None):
    name, col, tip = EVIDENCE.get(et, (et, "#475569", ""))
    c = f" · {round(conf * 100)}%" if conf is not None else ""
    solara.HTML(tag="span", unsafe_innerHTML=f'<span title="{tip}" style="display:inline-block;padding:1px 8px;border:1px solid {col};color:{col};border-radius:10px;font-size:12px">{name}{c}</span>')


def not_loaded(what):
    solara.Warning(f"Not available yet: {what}. The atlas shows this instead of an empty list, because empty would look like 'none exist'.", icon=True)


QUICK = [
    ("Maria", "We have a diagnosis of Gaucher disease. What existing research assets or shared pathways can we adapt instead of starting from scratch?"),
    ("Maria", "Show me the mechanism cluster for lysosomal storage clearance failure and which other disease groups share it."),
    ("Devon", "Explain Pompe disease in plain language, in three cards."),
    ("Devon", "Are there active clinical trials for Fabry disease enrolling near Harare, Zimbabwe?"),
    ("Dr. Osei / Priya", "Which bridges connect different mechanism clusters?"),
    ("Symptoms", "enlarged spleen and bone pain"),
]
chat_msgs = solara.reactive([])


@solara.lab.task
def chat_ask(text):
    from atlas import chat
    hist = [{"role": m["role"], "content": m["content"]} for m in chat_msgs.value] + [{"role": "user", "content": text}]
    chat_msgs.value = chat_msgs.value + [{"role": "user", "content": text}]
    ans, log, how = chat.ask(A, hist)
    chat_msgs.value = chat_msgs.value + [{"role": "assistant", "content": ans, "how": how, "tools": [t[0] for t in log]}]


@solara.component
def Chat():
    from atlas import chat
    box = solara.use_reactive("")
    prov = chat.provider()
    solara.Markdown("**Atlas assistant.** " + (f"AI model connected ({'IBM Granite via watsonx.ai' if prov == 'watsonx' else prov}); it must call atlas tools before answering." if prov else
                    "No AI key detected, so answers are built directly from atlas data by templates (still real data, less fluent). Set OPENAI_API_KEY or GEMINI_API_KEY to turn the AI on."))
    with solara.Row(style={"flex-wrap": "wrap"}):
        for who, q in QUICK:
            solara.Button(f"{who}: {q[:46]}…" if len(q) > 46 else f"{who}: {q}", on_click=lambda q=q: chat_ask(q), outlined=True, small=True)
    for m in chat_msgs.value:
        with solara.Card("You" if m["role"] == "user" else "Atlas"):
            solara.Markdown(m["content"])
            if m.get("how"):
                solara.Text(f"How this was made: {m['how']} · tools: {', '.join(m['tools']) or 'none'}", style={"font-size": "11px", "color": "#64748b"})
    if chat_ask.pending:
        solara.ProgressLinear(True)
    with solara.Row():
        solara.InputText("Ask about a disease, gene, feature, trial or connection", value=box, continuous_update=True)
        solara.Button("Send", on_click=lambda: (chat_ask(box.value), box.set("")), disabled=not box.value.strip() or chat_ask.pending)


# ------------------------------------------------------------------ pages
@solara.component
def Home():
    q = solara.use_reactive("")
    mode = solara.use_reactive("Name, gene or ID")
    solara.Markdown("### Start with a disease, a gene or a feature")
    solara.ToggleButtonsSingle(value=mode, values=["Name, gene or ID", "Symptoms / features"])
    solara.InputText("Search", value=q, continuous_update=False)
    qs = q.value.strip()
    if not qs:
        solara.Markdown(f"{META['counts']['diseases']} lysosomal storage diseases · {META['counts']['clusters']} mechanism/phenotype clusters · "
                        f"{META['counts']['nodes']} nodes · {META['counts']['edges']} edges (HPO release {META.get('hpo_release')}).")
        return
    if mode.value == "Symptoms / features":
        r = A.symptom_search(qs)
        solara.Info(r.get("notice", "Conditions in this atlas whose research annotations mention these features. Not a diagnosis."))
        if not r["diseases"]:
            solara.Markdown("No HPO feature matched. Try other wording, e.g. *enlarged spleen*, *seizures*, *cherry red spot*.")
        else:
            solara.Markdown("Matched features: " + ", ".join(p["label"] for p in r["matched_phenotypes"]))
        for d in r["diseases"]:
            with solara.Row(style={"align-items": "center"}):
                solara.Button(d["label"], on_click=lambda i=d["id"]: open_disease(i), text=True)
                solara.Text(f"mentions: {', '.join(d['matched_features'])}")
        return
    res = A.search(qs, None, 12)
    if not res:
        solara.Markdown(f"Nothing in this atlas matches **{qs}**. That does not mean the condition doesn't exist: only {META['counts']['diseases']} lysosomal diseases are loaded. "
                        "Next steps: ask a clinician or NORD / Orphanet about related conditions.")
    for r in res:
        n = A.nodes[r["id"]]
        with solara.Row(style={"align-items": "center"}):
            if n["type"] == "disease":
                solara.Button(f"{r['label']}", on_click=lambda i=r["id"]: open_disease(i), text=True)
            else:
                solara.Text(f"{r['label']}")
            solara.Text(f"{n['type']} · {r['id']}" + (f" · matched synonym “{r['matched_text']}”" if r.get("matched_on") == "alias" else ""))
        if n["type"] == "gene":
            ds = [d for d in DISEASES if n["label"] in d.get("genes", [])]
            solara.Markdown("Diseases with this gene: " + (", ".join(d["label"] for d in ds) or "none in this slice"))
            for d in ds[:6]:
                solara.Button(d["label"], on_click=lambda i=d["id"]: open_disease(i), text=True, small=True)
        if n["type"] == "mechanism":
            solara.Button("Open in Scout", on_click=lambda i=r["id"]: (scout_mech.set(i), view.set("Scout")), text=True, small=True)


scout_mech = solara.reactive("MECH:SPHINGOLIPID")


def graph_fig(center, limit=40):
    g = A.graph(center, 1, limit)
    import math
    ns = g["nodes"]
    pos = {}
    others = [n for n in ns if n["id"] != center]
    pos[center] = (0, 0)
    for i, n in enumerate(others):
        a = 2 * math.pi * i / max(1, len(others))
        pos[n["id"]] = (math.cos(a), math.sin(a))
    fig = go.Figure()
    for e in g["edges"]:
        if e["source"] in pos and e["target"] in pos:
            (x0, y0), (x1, y1) = pos[e["source"]], pos[e["target"]]
            dashed = e["evidence_type"] in ("inferred", "predicted")
            fig.add_trace(go.Scatter(x=[x0, x1], y=[y0, y1], mode="lines", hoverinfo="text", text=f"{e['type']} · {e['evidence_type']} · {round(e['confidence']*100)}%",
                                     line=dict(color="#d97706" if dashed else "#94a3b8", width=1 + 2 * e["confidence"], dash="dash" if dashed else "solid"), showlegend=False))
    fig.add_trace(go.Scatter(x=[pos[n["id"]][0] for n in ns], y=[pos[n["id"]][1] for n in ns], mode="markers+text", textposition="top center",
                             text=[n["label"][:24] for n in ns], hovertext=[f"{n['type']} · {n['id']}" for n in ns], hoverinfo="text",
                             marker=dict(size=[26 if n["id"] == center else 14 for n in ns], color=[CLUSTER_COL.get(n.get("cluster"), "#64748b") for n in ns]), showlegend=False))
    fig.update_layout(height=460, margin=dict(l=0, r=0, t=0, b=0), xaxis=dict(visible=False), yaxis=dict(visible=False), plot_bgcolor="white")
    return fig


@solara.component
def SitesPanel(did):
    solara.Markdown("#### Trials near you")
    names = sorted(regions.C)
    solara.Select("Your country (not stored anywhere)", values=[""] + names, value=country)
    st = A.site_stats(did)
    if not st["total_sites"]:
        not_loaded("ClinicalTrials.gov sites for this disease (run scripts/ingest_remote.py)")
        return
    r = A.sites(did, country.value or None)
    if r.get("gap"):
        solara.Warning(r["gap"]["message"] + " " + r["gap"]["suggestion"])
    rows = r.get("sites", [])
    if rows:
        df = pd.DataFrame(rows)[["trial", "title", "status", "facility", "city", "country"] + (["distance_km"] if "distance_km" in rows[0] else [])]
        solara.DataFrame(df)
    solara.Markdown("Sites by continent: " + ", ".join(f"{k}: {v}" for k, v in st["by_continent"]))


@solara.component
def Disease():
    if not disease_id.value:
        solara.Info("Pick a disease from Home, Clusters or Scout.")
        return
    did = disease_id.value
    d, a = A.disease(did), A.action(did)
    conns = A.connections(did, 8)
    solara.Info(a["notice"])
    solara.Markdown(f"## {d['label']}")
    with solara.Row():
        for x in d.get("xrefs", []):
            kind, _, code = x.partition(":")
            url = {"OMIM": f"https://omim.org/entry/{code}", "ORPHA": f"https://www.orpha.net/en/disease/detail/{code}"}.get(kind)
            solara.HTML(tag="span", unsafe_innerHTML=f'<a href="{url}" target="_blank">{x}</a> &nbsp;' if url else f"{x} &nbsp;")
        solara.Text(f"{did} · cluster {d['cluster']} · genes {', '.join(d.get('genes', [])) or 'none mapped'}")

    top = a["next_steps"][0]["step"] if a["next_steps"] else "No supported next step was found."
    c1, c2, c3 = ("What it is", f"{d['label']} is in the group “{d['cluster_info']['label']}”. {d['n_phenotypes']} features are recorded for it."), \
                 ("What is connected", a["headline"]), ("What you could do this week", top)
    with solara.ColumnsResponsive(4):
        for t, body in (c1, c2, c3):
            with solara.Card(t):
                solara.Markdown(body)

    solara.Markdown("### Leads")
    for lead in a["supported_leads"]:
        with solara.Card("Supported lead: " + lead["who"]["label"]):
            solara.Markdown(lead.get("why", ""))
            if lead.get("caveat"):
                solara.Markdown(f"*Caveat:* {lead['caveat']}")
            if lead["who"]["type"] == "disease":
                solara.Button("Open this disease", on_click=lambda i=lead["who"]["id"]: open_disease(i), text=True, small=True)
            if lead["who"].get("url"):
                solara.HTML(tag="a", unsafe_innerHTML=f'<a href="{lead["who"]["url"]}" target="_blank">Website</a>' + ("" if lead["who"].get("verified") else " · <b>unverified seed, confirm before contacting</b>"))
    if not a["supported_leads"]:
        solara.Warning("No supported lead found in the loaded evidence. See the gaps below for what could change that.")
    solara.Markdown("**Hypotheses (not yet supported by independent evidence)**")
    for lead in a["unsupported_leads"]:
        w = lead["who"]
        with solara.Row(style={"align-items": "center"}):
            solara.Button(w["label"], on_click=lambda i=w["id"]: open_disease(i), text=True)
            solara.Text(f"similarity {lead.get('score', 0):.2f}")
        if lead.get("same_gene_different_variants"):
            solara.Warning("Same gene, different variants: check the mechanism before joining forces.")

    with solara.Details("Next steps and what to verify"):
        for s in a["next_steps"]:
            solara.Markdown("- " + s["step"] + ("\n  - Verify: " + "; ".join(s["verify"]) if s.get("verify") else ""))
    with solara.Details("Gaps: what is not known yet", expand=True):
        for g in a["gaps"]:
            solara.Markdown("- " + g)

    with solara.Details("Connections and the evidence behind them"):
        for c in conns:
            with solara.Row(style={"align-items": "center", "flex-wrap": "wrap"}):
                solara.Button(c["disease"]["label"], on_click=lambda i=c["disease"]["id"]: open_disease(i), text=True)
                badge(c["edge"]["evidence_type"], c["edge"]["confidence"])
            solara.Markdown(c["edge"]["explanation"])
            if c["edge"].get("contradicting_edges"):
                solara.Warning(f"{len(c['edge']['contradicting_edges'])} contradicting claim(s) on record.")
    with solara.Details("Neighbourhood graph (dashed = inferred)"):
        solara.FigurePlotly(graph_fig(did))
    with solara.Details("Genes, protein structure and drugs"):
        for sym in d.get("genes", []):
            gn = A.nodes.get("GENE:" + sym, {})
            solara.Markdown(f"**{sym}**" + (f" · {gn['protein_name']}" if gn.get("protein_name") else ""))
            if not gn.get("uniprot"):
                not_loaded("UniProt / AlphaFold / Open Targets details for this gene (run scripts/ingest_genes.py)")
                continue
            links = [f"[UniProt {gn['uniprot']}](https://www.uniprot.org/uniprotkb/{gn['uniprot']})"]
            if gn.get("alphafold_url"):
                links.append(f"[AlphaFold predicted structure]({gn['alphafold_url']})")
            if gn.get("opentargets_url"):
                links.append(f"[Open Targets]({gn['opentargets_url']})")
            solara.Markdown(" · ".join(links))
            if gn.get("tractability"):
                solara.Markdown("Tractability flags: " + ", ".join(gn["tractability"][:6]))
            dr = gn.get("drugs") or {}
            if dr.get("count"):
                solara.Markdown(f"{dr['count']} known drug/clinical-candidate record(s) for this target, e.g. " + ", ".join(f"{x['drug']} ({x['stage']})" for x in dr.get("top", [])[:4] if x.get("drug"))
                                + ". A drug acting on this target is not evidence it helps this disease.")
            elif "drugs" in gn:
                solara.Markdown("No known drugs recorded for this target in Open Targets.")
        solara.Text("A predicted structure shows what a protein may look like; it does not show how a variant causes disease.", style={"font-size": "12px", "color": "#64748b"})
    with solara.Details("Patient groups"):
        for g in d["patient_groups"]:
            solara.Markdown(f"**{g['label']}** {'' if g.get('verified') else '(unverified seed)'} · shares {', '.join(g['shared_genes']) or 'n/a'} · [{g.get('url', '')}]({g.get('url', '')})")
        if not d["patient_groups"]:
            solara.Markdown("No patient group is indexed for this disease. Closest related communities appear under Leads.")
    with solara.Details("Features (rarest first)"):
        solara.DataFrame(pd.DataFrame(sorted(d["top_phenotypes"], key=lambda p: -p["ic"])[:15])[["name", "hpo", "ic", "evidence_codes"]].astype({"evidence_codes": str}))
    with solara.Details("Predicted related conditions (graph neural network)"):
        p = A.predictions(did)
        if not p:
            not_loaded("graph neural network predictions (run scripts/train_gnn.py)")
        else:
            gnn = META.get("gnn") or {}
            ev = gnn.get("multi_split_eval") or {}
            solara.Markdown(f"**A model's guess, not evidence.** Held-out test: GNN AUC {gnn.get('test_auc')} vs a simple phenotype-similarity baseline {gnn.get('baseline_auc')}"
                            + (f" (average over {len(ev['splits'])} splits: GNN {ev['gnn_mean']}, baseline {ev['baseline_mean']})." if ev else ".")
                            + (" On this small graph the simple baseline is the better predictor, so treat these as candidates to check, not findings." if ev and not ev.get("gnn_beats_baseline") else ""))
            for x in p:
                solara.Button(f"{x['disease']['label']} ({x['score']:.2f})", on_click=lambda i=x["disease"]["id"]: open_disease(i), text=True)
    with solara.Details("Prevalence by region"):
        if "prevalence" in d or A.nodes[did].get("prevalence"):
            for p in A.nodes[did]["prevalence"]:
                solara.Text(f"{p['region']}: {p['class']}")
        else:
            not_loaded("Orphadata prevalence (run scripts/ingest_extra.py prevalence)")
    with solara.Details("Trial sites"):
        SitesPanel(did)


@solara.component
def Clusters():
    cid = solara.use_reactive("CL:1")
    solara.Select("Cluster", values=list(A.clusters), value=cid)
    c = A.cluster(cid.value)
    solara.Markdown(f"### {c['label']}\n{c['size']} diseases · top genes {', '.join(c['top_genes'])}")
    solara.Markdown("**Members (ranked by centrality)**")
    for m in c["members"][:25]:
        solara.Button(f"{m['label']}  ·  {m['centrality']:.0f}", on_click=lambda i=m["id"]: open_disease(i), text=True, small=True)
    solara.Markdown("**Bridges to other clusters (similar symptoms, different mechanism group)**")
    for b in c["bridges"]:
        solara.Markdown(f"- {b['from']} ↔ {b['to']} ({b['to_cluster']}, similarity {b['score']:.2f}). Inferred from symptoms; mechanism unconfirmed.")
    if not c["bridges"]:
        solara.Text("None above the similarity threshold.")
    solara.Markdown("**Patient groups**")
    for g in c["patient_groups"]:
        solara.Markdown(f"- {g['label']} {'' if g.get('verified') else '(unverified)'}")


@solara.component
def Scout():
    mechs = {n["id"]: n["label"] for n in A.nodes.values() if n["type"] == "mechanism"}
    solara.Select("Mechanism", values=list(mechs), value=scout_mech)
    solara.Markdown(f"### {mechs.get(scout_mech.value, '')}")
    for i, row in enumerate(A.scout(scout_mech.value), 1):
        with solara.Card(f"#{i} {row['label']}"):
            solara.Markdown(f"{len(row['diseases'])} diseases · {len(row['patient_groups'])} patient groups · {row['trials']} ingested trials  \n*{row['rank_note']}*")
            if not row["trials"]:
                solara.Text("Trials: not loaded yet" if "ClinicalTrials.gov" in " ".join(META["sources_not_loaded"]) else "No trials found")
            solara.Markdown(", ".join(d["label"] for d in row["diseases"][:12]))
    solara.Markdown("#### Live Open Targets check for a gene")
    sym = solara.use_reactive("")
    solara.InputText("Gene symbol, e.g. GBA1", value=sym)
    task = ot_lookup
    solara.Button("Look up", on_click=lambda: task(sym.value), disabled=not sym.value.strip())
    if task.pending:
        solara.ProgressLinear(True)
    elif task.error:
        solara.Error(f"Open Targets did not answer: {task.exception}")
    elif task.value:
        r = task.value
        if not r.get("found"):
            solara.Warning(f"{r['symbol']} not found in Open Targets.")
        else:
            solara.Markdown(f"**{r['name']}** · [Open Targets]({r['url']}) · live result")
            solara.Markdown("Tractability: " + (", ".join(f"{t['modality']}: {t['label']}" for t in r["tractability"]) or "none flagged"))
            solara.Markdown(f"Known drugs/candidates: {(r['drugs'] or {}).get('count', 0)}")


@solara.lab.task
def ot_lookup(sym):
    from atlas import opentargets
    return opentargets.target(sym.strip())


@solara.component
def PathView():
    s = solara.use_reactive(DISEASES[0]["id"])
    t = solara.use_reactive(next(n["id"] for n in DISEASES if "Parkinson" in n["label"]))
    opts = [{"label": n["label"], "value": n["id"]} for n in DISEASES]
    solara.Select("From", values=opts, value=s)
    solara.Select("To", values=opts, value=t)
    r = A.path(s.value, t.value)
    if not r["supported"]:
        solara.Warning("No supported route in the loaded evidence. " + r.get("explanation", ""))
        return
    solara.Markdown("**Route:** " + " → ".join(n["label"] for n in r["nodes"]))
    for e in r["edges"]:
        with solara.Row(style={"align-items": "center"}):
            badge(e["evidence_type"], e["confidence"])
            solara.Text(e["type"].replace("_", " "))
        solara.Markdown(e.get("explanation", ""))
    if any(e["evidence_type"] in ("inferred", "predicted") for e in r["edges"]):
        solara.Warning("This route contains an inferred link: treat it as a hypothesis.")


@solara.lab.task
def run_review(subject, relation, obj, evidence):
    from atlas import llm
    if not llm._reviewers("", {}, ""):
        raise RuntimeError("no reviewer keys set (OPENAI_API_KEY / GEMINI_API_KEY / ANTHROPIC_API_KEY)")
    return llm.review_claim({"subject": subject, "relation": relation, "object": obj, "stance": "supports", "span": evidence[:300]}, "", evidence)


@solara.component
def PeerReview():
    sub, rel, obj, ev = (solara.use_reactive(x) for x in ("GBA1", "causes", "Gaucher disease", ""))
    solara.Markdown("Each model reviews the claim independently against the evidence text you paste. “N-model verified” is shown only for models that actually answered.")
    solara.InputText("Subject", value=sub); solara.InputText("Relation", value=rel); solara.InputText("Object", value=obj)
    solara.InputText("Evidence text (abstract or edge text)", value=ev, continuous_update=False)
    solara.Button("Run review", on_click=lambda: run_review(sub.value, rel.value, obj.value, ev.value), disabled=not ev.value.strip())
    if run_review.pending:
        solara.ProgressLinear(True)
    elif run_review.error:
        solara.Error(str(run_review.exception))
    elif run_review.value:
        r = run_review.value
        solara.Markdown(f"**{r['level']} {'verified' if r['accepted'] else 'NOT verified'}**")
        with solara.ColumnsResponsive(4):
            for v in r["votes"]:
                with solara.Card(v["model"]):
                    solara.Markdown(f"**{v['verdict']}**\n\n{v.get('reason', '')}")


@solara.component
def Sources():
    cnt = {}
    for s in SOURCES:
        cnt[s["status"]] = cnt.get(s["status"], 0) + 1
    solara.Markdown("Loaded now: " + ", ".join(META["sources_loaded"]) + "\n\nStatus counts: " + ", ".join(f"{k}: {v}" for k, v in cnt.items()))
    solara.Markdown("**Limitations**\n" + "\n".join("- " + x for x in META["limitations"]))
    solara.DataFrame(pd.DataFrame(SOURCES)[["name", "status", "method", "layer", "note"]])


@solara.component
def Page():
    with solara.AppBar():
        solara.AppBarTitle("Rare Disease Atlas")
    with solara.Column(style={"max-width": "1100px", "margin": "0 auto", "padding": "8px"}):
        solara.Info(META["notice"])
        solara.ToggleButtonsSingle(value=view, values=VIEWS)
        {"Chat": Chat, "Home": Home, "Disease": Disease, "Clusters": Clusters, "Scout": Scout, "Path": PathView, "Peer review": PeerReview, "Sources": Sources}[view.value]()
        if META["sources_not_loaded"]:
            solara.Text("Not yet ingested: " + ", ".join(META["sources_not_loaded"]), style={"font-size": "12px", "color": "#92400e"})
