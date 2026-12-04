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
VIEWS = ["Chat", "Symptoms", "Home", "Disease", "Clusters", "GNN", "Scout", "Path", "Peer review", "Sources"]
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
sym_msgs = solara.reactive([])
SYM_STARTERS = ["My child has a swollen belly and bone pain", "She keeps stumbling and seems to be losing skills she had", "A doctor mentioned a cherry red spot in his eye"]


def _ask(msgs, text, mode):
    from atlas import chat
    hist = [{"role": m["role"], "content": m["content"]} for m in msgs.value] + [{"role": "user", "content": text}]
    msgs.value = msgs.value + [{"role": "user", "content": text}]
    ans, log, how = chat.ask(A, hist, mode)
    msgs.value = msgs.value + [{"role": "assistant", "content": ans, "how": how, "tools": [t[0] for t in log]}]


@solara.lab.task
def chat_ask(text): _ask(chat_msgs, text, "chat")


@solara.lab.task
def sym_ask(text): _ask(sym_msgs, text, "symptoms")


def model_status():
    from atlas import chat
    ps = chat.providers()
    names = {"watsonx": "IBM Granite (watsonx.ai)", "openai": "OpenAI", "gemini": "Gemini"}
    if ps:
        solara.Markdown("**AI connected.** Tried in this order: " + " → ".join(names[x] for x in ps) + ". If one fails (for example no credits) the next is used. It must call atlas tools before answering.")
    else:
        solara.Markdown("**No AI key detected**, so answers are built from atlas data by templates (real data, less fluent, no follow-up questions).")
    hint = chat.setup_hint()
    if hint:
        solara.Warning(hint)


def Conversation(msgs, task, starters, label):
    box = solara.use_reactive("")
    with solara.Row(style={"flex-wrap": "wrap"}):
        for q in starters:
            solara.Button(q if len(q) < 60 else q[:58] + "…", on_click=lambda q=q: task(q), outlined=True, small=True)
    for m in msgs.value:
        with solara.Card("You" if m["role"] == "user" else "Atlas"):
            solara.Markdown(m["content"])
            if m.get("how"):
                solara.Text(f"How this was made: {m['how']} · tools: {', '.join(m['tools']) or 'none'}", style={"font-size": "11px", "color": "#64748b"})
    if task.pending:
        solara.ProgressLinear(True)
    with solara.Row():
        solara.InputText(label, value=box, continuous_update=True)
        solara.Button("Send", on_click=lambda: (task(box.value), box.set("")), disabled=not box.value.strip() or task.pending)
    if msgs.value:
        solara.Button("Start over", on_click=lambda: msgs.set([]), text=True, small=True)


@solara.component
def Chat():
    model_status()
    Conversation(chat_msgs, chat_ask, [q for _, q in QUICK], "Ask about a disease, gene, feature, trial, new research or connection")


@solara.component
def Symptoms():
    solara.Markdown("### Describe what you are seeing, in your own words")
    solara.Markdown("Say it however you would say it to a friend. The assistant looks for matching clinical features, shows conditions whose research annotations mention them, "
                    "and asks follow-up questions to narrow things down. **This is not a diagnosis**; take what you learn to a clinician or a patient group.")
    model_status()
    Conversation(sym_msgs, sym_ask, SYM_STARTERS, "Describe a symptom, or answer the question above")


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
            solara.Markdown("No clinical feature matched those exact words.")
            solara.Button("Describe it in a conversation instead (AI helps translate and asks follow-up questions)", on_click=lambda: (view.set("Symptoms"), sym_ask(qs)))
        else:
            solara.Markdown("Matched features: " + ", ".join(p["label"] for p in r["matched_phenotypes"]))
        for d in r["diseases"]:
            with solara.Row(style={"align-items": "center"}):
                solara.Button(d["label"], on_click=lambda i=d["id"]: open_disease(i), text=True)
                solara.Text(f"mentions: {', '.join(d['matched_features'])}")
        return
    res = A.search(qs, None, 12)
    if not res:
        r = A.symptom_search(qs)
        if r["diseases"]:
            solara.Info("No disease, gene or ID is called that, so I read it as symptoms. Conditions in this atlas whose annotations mention them (not a diagnosis):")
            solara.Markdown("Matched features: " + ", ".join(p["label"] for p in r["matched_phenotypes"]))
            for d in r["diseases"]:
                with solara.Row(style={"align-items": "center"}):
                    solara.Button(d["label"], on_click=lambda i=d["id"]: open_disease(i), text=True)
                    solara.Text(f"mentions: {', '.join(d['matched_features'])}")
            solara.Button("Describe it in a conversation to narrow it down", on_click=lambda: (view.set("Symptoms"), sym_ask(qs)))
            return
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
        lv = live_lookup.value[1] if live_lookup.value and live_lookup.value[0] == did else None
        if lv and lv["trials"].get("ok") and lv["trials"].get("items"):
            mine = country.value
            items = lv["trials"]["items"] + (lv["upcoming_trials"].get("items") or [] if lv["upcoming_trials"].get("ok") else [])
            seen, rows = set(), []
            for i in items:
                if i["nct"] in seen: continue
                seen.add(i["nct"]); rows.append({"trial": i["nct"], "title": i["title"][:80], "status": i["status"], "countries": ", ".join(i["countries"]) or "not listed"})
            solara.Markdown(f"Live from ClinicalTrials.gov (retrieved {lv['trials']['retrieved']}): countries each trial lists. City-level sites and distances need the saved ingest (weekly refresh).")
            if mine:
                near = [r for r in rows if mine in r["countries"]]
                (solara.Success if near else solara.Warning)(f"{len(near)} of these {len(rows)} trial(s) list {mine}." + ("" if near else " None list your country: that is not the same as none being possible. Ask the sponsor or a patient group about remote or travel options."))
            solara.DataFrame(pd.DataFrame(rows))
            return
        not_loaded("trial sites for this disease. Press 'Check for new research now' above for a live list by country, or run the weekly data refresh for full city-level sites")
        return
    r = A.sites(did, country.value or None)
    if r.get("gap"):
        solara.Warning(r["gap"]["message"] + " " + r["gap"]["suggestion"])
    rows = r.get("sites", [])
    if rows:
        df = pd.DataFrame(rows)[["trial", "title", "status", "facility", "city", "country"] + (["distance_km"] if "distance_km" in rows[0] else [])]
        solara.DataFrame(df)
    solara.Markdown("Sites by continent: " + ", ".join(f"{k}: {v}" for k, v in st["by_continent"]))


@solara.lab.task
def live_lookup(did):
    from atlas import live
    return did, live.whats_new(A.nodes[did])


def _live_block(title, b, kind):
    solara.Markdown(f"**{title}**")
    if not b.get("ok"):
        solara.Warning(f"Could not reach this source just now ({b.get('error')}). That is not the same as 'nothing new'.")
        return
    items = b.get("items") or []
    solara.Markdown(f"{b.get('total', len(items))} matching · retrieved {b['retrieved']}" + (" (cached)" if b.get("cached") else "") + f" · [see all]({b['url']})")
    if not items:
        solara.Markdown("None found for this search wording.")
    for i in items:
        if kind == "trial":
            solara.Markdown(f"- [{i['nct']}]({i['url']}) {i['title']} · {i['status']}" + (f" · {i['phase']}" if i.get("phase") else "") + (f" · updated {i['last_update']}" if i.get("last_update") else "")
                            + (f" · {', '.join(i['countries'][:4])}" if i.get("countries") else ""))
        else:
            solara.Markdown(f"- [{i['title']}]({i['url']}) · {i.get('journal') or ''} · {i.get('date') or ''}")


@solara.component
def LiveResearch(did):
    solara.Markdown("Looked up from ClinicalTrials.gov and PubMed when you press the button, so it is current, not a saved copy. Trials and papers shown here are not vetted by this atlas.")
    solara.Button("Check for new research now", on_click=lambda: live_lookup(did), disabled=live_lookup.pending, color="primary")
    if live_lookup.pending:
        solara.ProgressLinear(True)
    elif live_lookup.error:
        solara.Error(f"Live lookup failed: {live_lookup.exception}")
    elif live_lookup.value and live_lookup.value[0] == did:
        r = live_lookup.value[1]
        solara.Markdown(f"Searched as: *{r['name_used']}*")
        _live_block("Not yet recruiting (upcoming)", r["upcoming_trials"], "trial")
        _live_block("Active trials, most recently updated", r["trials"], "trial")
        _live_block("Newest papers (last 12 months)", r["papers"], "paper")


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
        lv = live_lookup.value[1] if live_lookup.value and live_lookup.value[0] == did else None
        if lv and lv["trials"].get("ok"):
            solara.Info(f"Live lookup (retrieved {lv['trials']['retrieved']}) found {lv['trials'].get('total')} active trial(s) and {(lv['papers'] or {}).get('total', 'an unknown number of')} paper(s) in the last year. "
                        "The gaps below describe the saved copy of the atlas, which the weekly refresh has not filled yet.")
        for g in a["gaps"]:
            if g.startswith("No trials loaded"):
                g = "Saved atlas copy: no trials ingested for this disease yet. Press the button in 'Live research' above to look them up right now."
            elif g.startswith("Literature evidence not loaded"):
                g = "Saved literature evidence is not loaded, so links in this atlas rest on HPO annotations and curated pathways. The live panel lists new papers, but they are not read or linked into the graph."
            solara.Markdown("- " + g)

    with solara.Details("Connections and the evidence behind them"):
        for c in conns:
            with solara.Row(style={"align-items": "center", "flex-wrap": "wrap"}):
                solara.Button(c["disease"]["label"], on_click=lambda i=c["disease"]["id"]: open_disease(i), text=True)
                badge(c["edge"]["evidence_type"], c["edge"]["confidence"])
            solara.Markdown(c["edge"]["explanation"])
            if c["edge"].get("contradicting_edges"):
                solara.Warning(f"{len(c['edge']['contradicting_edges'])} contradicting claim(s) on record.")
    with solara.Details("Live research: upcoming and recruiting trials, newest papers", expand=True):
        LiveResearch(did)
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


_GNN_POS, _GNN_NODES = {}, []


def gnn_network_fig(selected=None):
    """All GNN-predicted links as one network. Layout is for readability only (distance means nothing). The selected disease and its predicted links are highlighted."""
    import networkx as nx
    ed = [e for e in A.edges.values() if e["type"] == "gnn_predicted"]
    G = nx.Graph()
    for e in ed:
        G.add_edge(e["source"], e["target"])
    if not _GNN_POS:
        _GNN_POS.update(nx.spring_layout(G, seed=3, k=0.6))
    ns = list(G.nodes)
    _GNN_NODES[:] = ns
    near = set(G.neighbors(selected)) | {selected} if selected in G else set()
    fig = go.Figure()
    for e in ed:
        (x0, y0), (x1, y1) = _GNN_POS[e["source"]], _GNN_POS[e["target"]]
        hot = selected in (e["source"], e["target"])
        fig.add_trace(go.Scatter(x=[x0, x1], y=[y0, y1], mode="lines", hoverinfo="text", showlegend=False,
                                 text=f"{DLAB.get(e['source'])} ↔ {DLAB.get(e['target'])} · score {e['score']:.2f} · {'novel' if e.get('novel') else 'already linked'}",
                                 line=dict(color="#0e7490" if hot else ("#cbd5e1" if selected else "#7aa5b3"), width=3.5 if hot else 0.8, dash="solid" if hot else "dash")))
    fig.add_trace(go.Scatter(x=[_GNN_POS[n][0] for n in ns], y=[_GNN_POS[n][1] for n in ns], mode="markers", hoverinfo="text", showlegend=False,
                            hovertext=[f"{DLAB.get(n, n)} · {G.degree[n]} predicted link(s) · click to inspect" for n in ns],
                            marker=dict(size=[(22 if n == selected else 8 + 3 * G.degree[n]) for n in ns], opacity=[1 if (not selected or n in near) else 0.25 for n in ns],
                                        color=[CLUSTER_COL.get(A.nodes[n].get("cluster"), "#64748b") for n in ns],
                                        line=dict(width=[3 if n == selected else 1 for n in ns], color=["#111827" if n == selected else "white" for n in ns]))))
    fig.update_layout(height=560, margin=dict(l=0, r=0, t=0, b=0), xaxis=dict(visible=False), yaxis=dict(visible=False), plot_bgcolor="white", clickmode="event")
    return fig


gnn_pick = solara.reactive("")


def _gnn_click(data):
    try:
        pt = data["points"]
        if pt["trace_indices"][0] == len([e for e in A.edges.values() if e["type"] == "gnn_predicted"]):
            gnn_pick.value = DLAB.get(_GNN_NODES[pt["point_indices"][0]], "")
    except Exception:
        pass


@solara.component
def GNN():
    g = META.get("gnn")
    if not g:
        not_loaded("graph neural network results (run scripts/train_gnn.py)")
        return
    ev = g.get("multi_split_eval") or {}
    solara.Markdown("### The graph neural network, and how well it works")
    solara.Markdown(f"**Model:** {g['name']}, {g['layers']} layers, {g['dim']}-dimensional embeddings, trained on {g['n_train_edges']} gene→disease links across {g['n_nodes']} nodes. "
                    f"**How it learns:** each node starts from its neighbours (genes, symptoms, mechanisms) and repeatedly averages what they say; diseases that end up with similar vectors are predicted to be related. "
                    f"A fraction of known links is hidden during training and used to test it.")
    if ev:
        beats = ev.get("gnn_beats_baseline")
        (solara.Success if beats else solara.Warning)(
            f"Held-out accuracy (AUC, 0.5 = coin flip, 1.0 = perfect), averaged over {len(ev['splits'])} different splits: GNN {ev['gnn_mean']} ± {ev['gnn_sd']} vs simple phenotype-similarity baseline {ev['baseline_mean']} ± {ev['baseline_sd']}. "
            + ("The GNN beats the baseline." if beats else "The simple baseline is currently better, and the GNN's score swings a lot between splits. On a graph this small that is expected. Treat predictions as candidates to check."))
        df = pd.DataFrame(ev["splits"])
        fig = go.Figure([go.Bar(name="GNN", x=df["seed"].astype(str), y=df["gnn"], marker_color="#0e7490"), go.Bar(name="Baseline", x=df["seed"].astype(str), y=df["baseline"], marker_color="#94a3b8")])
        fig.update_layout(barmode="group", height=240, margin=dict(l=0, r=0, t=10, b=0), xaxis_title="train/test split", yaxis_title="AUC", yaxis_range=[0, 1])
        solara.FigurePlotly(fig)
    with_pred = sorted({e[k] for e in A.edges.values() if e["type"] == "gnn_predicted" for k in ("source", "target")}, key=lambda i: DLAB.get(i, i))
    solara.Markdown(f"### Explore the {g['n_predictions']} predicted links")
    solara.Markdown("**Click a dot in the network, or pick a disease**, to see what the model predicts for it and what the two diseases actually share. Teal = highlighted predictions; colour = mechanism cluster.")
    solara.Select("Disease", values=[DLAB.get(i, i) for i in with_pred], value=gnn_pick)
    sel = next((i for i in with_pred if DLAB.get(i, i) == gnn_pick.value), None)
    if sel:
        with solara.Card(f"Predictions for {gnn_pick.value}"):
            for x in A.predictions(sel, 10):
                o, other = A.pair_overlap(sel, x["disease"]["id"]), x["disease"]
                why = []
                if o["shared_genes"]: why.append("same gene " + ", ".join(o["shared_genes"]))
                if o["same_cluster"]: why.append("same mechanism cluster")
                if o["n_shared_features"]: why.append(f"{o['n_shared_features']} shared symptoms (e.g. {', '.join(o['top_shared_features'][:3])})")
                with solara.Row(style={"align-items": "center"}):
                    solara.Button(f"{other['label']} · score {x['score']:.2f}", on_click=lambda i=other["id"]: open_disease(i), text=True)
                    badge("predicted")
                    solara.Text("novel (no shared gene or strong symptom link)" if x["novel"] else "already supported by other evidence", style={"font-size": "12px"})
                solara.Markdown("  They share: " + ("; ".join(why) or "nothing direct in this graph; the model is relying on indirect neighbours") + ".")
            solara.Text("'They share' describes the graph, not the model's internal reasoning. A model-explanation method such as GNNExplainer would be needed for that.", style={"font-size": "11px", "color": "#64748b"})
    solara.FigurePlotly(gnn_network_fig(sel), on_click=_gnn_click)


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
    ids = {n["label"]: n["id"] for n in DISEASES}
    labs = list(ids)
    ls = solara.use_reactive(DLAB[s.value])
    lt = solara.use_reactive(DLAB[t.value])
    solara.Select("From", values=labs, value=ls)
    solara.Select("To", values=labs, value=lt)
    r = A.path(ids[ls.value], ids[lt.value])
    if not r["supported"]:
        solara.Warning("No supported route in the loaded evidence. " + r.get("explanation", ""))
        return
    why = " Reasons: " + "; ".join(r["strength_reasons"]) + "." if r["strength_reasons"] else ""
    if r["strength"] == "weak":
        solara.Warning("**Weak route: probably coincidence, not a real relationship.** Each step below is a real annotation, but the chain as a whole is not evidence that these two conditions are related." + why)
    elif r["strength"] == "moderate":
        solara.Info("Moderate route: a hypothesis worth checking, not a finding." + why)
    else:
        solara.Success("Short route through a shared gene or mechanism. Still a lead to verify with a clinician or researcher, not a conclusion.")
    solara.Markdown("**Route:** " + " → ".join(n["label"] for n in r["nodes"]))
    for e in r["edges"]:
        with solara.Row(style={"align-items": "center"}):
            badge(e["evidence_type"], e["confidence"])
            solara.Text(e["type"].replace("_", " "))
        solara.Markdown(e.get("explanation", ""))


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
        {"Chat": Chat, "Symptoms": Symptoms, "GNN": GNN, "Home": Home, "Disease": Disease, "Clusters": Clusters, "Scout": Scout, "Path": PathView, "Peer review": PeerReview, "Sources": Sources}[view.value]()
        if META["sources_not_loaded"]:
            solara.Text("Not yet ingested: " + ", ".join(META["sources_not_loaded"]), style={"font-size": "12px", "color": "#92400e"})
