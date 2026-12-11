"""FastAPI app. Run: uvicorn atlas.api:app --reload --port 8000   (docs at /docs)"""
import json, os, time
from collections import defaultdict, deque
from pathlib import Path

from fastapi import APIRouter, Body, Depends, FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from .store import Atlas

ROOT = Path(__file__).resolve().parent.parent
A = Atlas(os.getenv("ATLAS_GRAPH", ROOT / "data/graph.json"))

app = FastAPI(title="Rare Disease Atlas engine", version="0.1")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])
r = APIRouter()  # mounted at / (original contract) and at /api (used by the web front end)


_hits = defaultdict(deque)


def client_ip(request):
    """Render (and most hosts) append the real client address to X-Forwarded-For; the LAST entry is the one the trusted proxy added, so a visitor cannot fake it by sending their own header."""
    xff = request.headers.get("x-forwarded-for", "")
    return xff.split(",")[-1].strip() if xff else (request.client.host if request.client else "unknown")


def rate(bucket, default_n, window):
    """Per-visitor limit for endpoints that cost money or call other services. Memory only, resets on restart. Override with ATLAS_RATE_<BUCKET> (count), or ATLAS_RATE_DISABLE=1."""
    def dep(request: Request):
        if os.getenv("ATLAS_RATE_DISABLE") == "1": return
        n, now = int(os.getenv(f"ATLAS_RATE_{bucket.upper()}", default_n)), time.time()
        q = _hits[(bucket, client_ip(request))]
        while q and now - q[0] > window: q.popleft()
        if len(q) >= n:
            wait = int(window - (now - q[0])) + 1
            raise HTTPException(429, f"Too many requests just now. Please wait about {max(1, wait // 60)} minute(s) and try again. (This limit protects a free public demo.)", headers={"Retry-After": str(wait)})
        q.append(now)
        if len(_hits) > 5000:  # forget visitors with nothing recent
            for k in [k for k, v in _hits.items() if not v or now - v[-1] > window]: _hits.pop(k, None)
    return Depends(dep)


def need(i, t=None):
    n = A.nodes.get(i)
    if not n or (t and n["type"] != t):
        raise HTTPException(404, f"{t or 'node'} '{i}' not found")
    return n


@r.get("/health")
def health():
    return {"ok": True, "meta": A.meta}


@r.get("/sources")
def sources():
    from .sources import SOURCES
    return {"sources": SOURCES}


@r.get("/search")
def search(q: str, types: str = Query(None, description="comma list: disease,gene,phenotype,mechanism,patient_group"), limit: int = 10):
    res = A.search(q, types.split(",") if types else None, limit)
    return {"query": q, "results": res, "did_you_mean": None if res else A.did_you_mean(q)}


@r.get("/search/symptoms")
def search_symptoms(q: str, limit: int = 12):
    """Conditions whose HPO annotations mention the typed features, rarer features weigh more. Research annotation, not diagnosis."""
    return A.symptom_search(q, min(limit, 30))


@r.get("/target/{symbol}")
def target(symbol: str):
    """Live Open Targets lookup for a gene (tractability + known drugs). Returns 502 with the error if the service is unreachable."""
    from . import opentargets
    try:
        return opentargets.target(symbol)
    except Exception as e:
        raise HTTPException(502, f"Open Targets unreachable: {str(e)[:120]}")


@r.get("/node/{node_id}")
def get_node(node_id: str):
    n = need(node_id)
    return {"node": n, "edges": [A.edge_out(e) for e in sorted(A.adj[node_id], key=lambda e: -e["confidence"])[:60]]}


@r.get("/disease/{disease_id}")
def disease(disease_id: str):
    need(disease_id, "disease")
    return A.disease(disease_id)


@r.get("/disease/{disease_id}/connections")
def connections(disease_id: str, limit: int = 8):
    need(disease_id, "disease")
    return {"disease": A.brief(A.nodes[disease_id]), "connections": A.connections(disease_id, limit)}


_PRE = None


def precomputed(did):
    global _PRE
    if _PRE is None:
        f = ROOT / "data/explanations.json"
        _PRE = json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}
    return _PRE.get(did)


@r.get("/disease/{disease_id}/action")
def action(disease_id: str, explain: bool = False, live: bool = False):
    need(disease_id, "disease")
    r = A.action(disease_id)
    r["plain_language"], r["explanation_source"], r["peer_review"] = None, None, None
    if explain:
        pre = None if live else precomputed(disease_id)
        if pre:
            r["plain_language"], r["explanation_source"], r["peer_review"] = pre["text"], "ai_peer_reviewed", {"status": pre["status"], "reviews": pre["reviews"]}
        else:
            try:
                from .llm import explain as llm_explain
                x = llm_explain(r)
                r["plain_language"], r["explanation_source"], r["peer_review"] = x["text"], "ai_peer_reviewed", {"status": x["status"], "reviews": x["reviews"]}
            except Exception as e:  # no keys / network: template summary
                first = r["next_steps"][0]["step"] if r["next_steps"] else "No supported next step was found."
                r["plain_language"] = f"{r['headline']} Suggested first step: {first} Gaps: {' '.join(r['gaps'][:2])}"
                r["explanation_source"], r["llm_error"] = "template", str(e)[:160]
    return r


@r.get("/disease/{disease_id}/predictions")
def predictions(disease_id: str, limit: int = 8):
    need(disease_id, "disease")
    return {"disease": A.brief(A.nodes[disease_id]), "model": A.meta.get("gnn"), "predictions": A.predictions(disease_id, limit)}


@r.get("/disease/{disease_id}/sites")
def sites(disease_id: str, country: str = None, limit: int = 12):
    need(disease_id, "disease")
    return A.sites(disease_id, country, limit)


@r.get("/disease/{disease_id}/site-stats")
def site_stats(disease_id: str):
    need(disease_id, "disease")
    return A.site_stats(disease_id)


@r.get("/disease/{disease_id}/prevalence")
def prevalence(disease_id: str):
    n = need(disease_id, "disease")
    return {"disease": A.brief(n), "prevalence": n.get("prevalence", []), "available": "prevalence" in n}


@r.get("/graph")
def graph(center: str, depth: int = 1, limit: int = 80):
    need(center)
    return A.graph(center, min(depth, 3), min(limit, 200))


@r.get("/path")
def path(src: str, dst: str):
    need(src); need(dst)
    return A.path(src, dst)


@r.get("/clusters")
def clusters():
    return [{k: c[k] for k in ("id", "label", "size", "dominant_mechanism", "top_genes")} for c in A.clusters.values()]


@r.get("/clusters/{cid}")
def cluster(cid: str):
    if cid not in A.clusters:
        raise HTTPException(404, "cluster not found")
    return A.cluster(cid)


@r.get("/mechanisms")
def mechanisms():
    return [A.brief(n) for n in A.nodes.values() if n["type"] == "mechanism"]


@r.get("/mechanism/{mech_id}/scout")
def scout(mech_id: str):
    need(mech_id, "mechanism")
    return {"mechanism": A.brief(A.nodes[mech_id]), "clusters": A.scout(mech_id)}


@r.get("/overlaps")
def overlaps(cross_cluster_only: bool = True):
    r = [o for o in A.overlaps if o["cross_cluster"] or not cross_cluster_only]
    return {"note": "Investigators/organisations tied to more than one disease; names are string-matched, not disambiguated.",
            "available": bool(A.overlaps), "overlaps": r[:100]}


@r.post("/peer-review")
def peer_review(body: dict = Body(..., example={"subject": "GBA", "relation": "is associated with", "object": "Gaucher disease", "stance": "supports", "evidence": "abstract or edge text"})):
    """Independent multi-model review (OpenAI + Gemini + Claude, whichever keys are set) of one claim against the supplied evidence text."""
    from . import llm
    for k in ("subject", "relation", "object", "evidence"):
        if not body.get(k):
            raise HTTPException(422, f"missing '{k}'")
    if not llm._reviewers("", {}, ""):
        raise HTTPException(503, "no reviewer keys configured (OPENAI_API_KEY / GEMINI_API_KEY / ANTHROPIC_API_KEY)")
    c = {"subject": body["subject"], "relation": body["relation"], "object": body["object"], "stance": body.get("stance", "supports"), "span": body["evidence"][:300]}
    return llm.review_claim(c, body.get("title", ""), body["evidence"])


# ---------------------------------------------------------------- routes added for the web front end
def _growth_summary():
    f = ROOT / "data" / "eval" / "ai_growth.json"
    try:
        j = json.loads(f.read_text())
        return {k: j.get(k) for k in ("embedder", "baseline_mean", "text_mean", "combined_mean", "combined_wins", "keep", "verdict")}
    except Exception:
        return None


@r.get("/stats")
def stats():
    """Numbers for the Home page, all computed from the loaded graph (nothing typed in by hand)."""
    from collections import Counter
    m, g = A.meta, A.meta.get("gnn") or {}
    ms = g.get("multi_split_eval") or {}
    return {"diseases": m["counts"]["diseases"], "edges": len(A.edges), "built_at": m.get("built_at"), "hpo_release": m.get("hpo_release"),
            "evidence_counts": dict(Counter(e.get("evidence_type") or "unknown" for e in A.edges.values())),
            "sources_loaded": len(m.get("sources_loaded", [])), "sources_not_loaded": m.get("sources_not_loaded", []), "ai_growth": _growth_summary(),
            "gnn": {"test_auc": g.get("test_auc"), "baseline_auc": g.get("baseline_auc"), "multi_gnn": ms.get("gnn_mean"), "multi_baseline": ms.get("baseline_mean"),
                    "splits": len(ms.get("splits", [])), "beats_baseline": ms.get("gnn_beats_baseline")} if g else None}


@r.get("/meta")
def meta():
    """Everything the front end needs once: counts, notice, sources status, model status."""
    from .sources import SOURCES
    m = A.meta
    return {"counts": m["counts"], "notice": m["notice"], "hpo_release": m.get("hpo_release"), "built_at": m.get("built_at"), "slice": m.get("slice"),
            "sources_loaded": m["sources_loaded"], "sources_not_loaded": m["sources_not_loaded"], "limitations": m["limitations"], "gnn": m.get("gnn"), "sources": SOURCES}


@r.get("/diseases")
def diseases():
    """Light list of every disease (107 rows) so the client can search, filter and draw overviews without further calls."""
    return [{"id": n["id"], "label": n["label"], "cluster": n.get("cluster"), "genes": n.get("genes", []), "n_phenotypes": n.get("n_phenotypes", 0),
             "centrality": n.get("centrality"), "mechanisms": n.get("mechanisms", [])} for n in A.nodes.values() if n["type"] == "disease"]


@r.get("/disease/{disease_id}/page")
def disease_page(disease_id: str):
    """One round trip for the disease page."""
    need(disease_id, "disease")
    d = A.disease(disease_id)
    return {"disease": d, "action": A.action(disease_id), "connections": A.connections(disease_id, 10),
            "predictions": A.predictions(disease_id, 8), "gnn": A.meta.get("gnn"),
            "genes": [A.nodes["GENE:" + g] for g in d.get("genes", []) if "GENE:" + g in A.nodes],
            "prevalence": A.nodes[disease_id].get("prevalence"), "site_stats": A.site_stats(disease_id),
            "explanation": (precomputed(disease_id) or {}).get("text")}


@r.get("/disease/{disease_id}/adapt")
def disease_adapt(disease_id: str, limit: int = 6):
    """'What can we adapt?': related diseases and what each could lend, with the evidence type of every link."""
    need(disease_id, "disease")
    rows = A.adaptable(disease_id, max(1, min(limit, 10)))
    saved = sum(sum(r["saved_assets"].values()) for r in rows)
    gaps = []
    if not saved: gaps.append("Saved trial, paper and grant records are not loaded for these diseases. Use the live check, which asks ClinicalTrials.gov and PubMed directly.")
    if not rows: gaps.append("No related disease passed the similarity threshold in the loaded evidence. That means not enough data, not that nothing is related.")
    return {"disease": A.brief(A.nodes[disease_id]), "rows": rows, "gaps": gaps,
            "caveat": "A link is a reason to look, not proof that research or a trial design carries over. Check with a clinician or researcher before relying on it."}


@r.get("/disease/{disease_id}/claims")
def disease_claims(disease_id: str):
    """AI-extracted claims about this disease, each with the literal quote and the paper. Always a hypothesis, never a finding."""
    need(disease_id, "disease")
    out = []
    for e in A.edges.values():
        if e["type"] != "claim" or disease_id not in (e["source"], e["target"]): continue
        ev0 = (e.get("evidence") or [{}])[0]
        out.append({"subject": A.nodes[e["source"]]["label"], "relation": e.get("relation"), "object": A.nodes[e["target"]]["label"], "stance": e.get("stance"),
                    "quote": ev0.get("span"), "pmid": (ev0.get("source") or "").replace("PMID:", ""), "url": ev0.get("url"), "confidence": e.get("confidence"), "note": ev0.get("note")})
    return {"disease": A.brief(A.nodes[disease_id]), "claims": out, "label": "AI-extracted from abstracts and checked by other models. A hypothesis, not a finding.",
            "loaded": any(e["type"] == "claim" for e in A.edges.values())}


@r.get("/digest")
def digest():
    """The weekly digest written by scripts/make_digest.py, or an honest 'not generated yet'."""
    f = ROOT / "data" / "digest.json"
    try:
        return {"loaded": True, **json.loads(f.read_text(encoding="utf-8"))}
    except Exception:
        return {"loaded": False, "note": "No weekly digest has been generated yet. Use the live check on each disease page."}


@r.get("/disease/{disease_id}/watch", dependencies=[rate("live", 60, 600)])
def disease_watch(disease_id: str, days: int = 60, since: str | None = None):
    """Research watch: new papers and trial updates in the last `days` days; `since` (YYYY-MM-DD, kept in the visitor's browser) marks what is new to them."""
    need(disease_id, "disease")
    from . import live
    try:
        return live.watch(A.nodes[disease_id], max(7, min(days, 365)), since)
    except Exception as e:
        raise HTTPException(502, f"live lookup failed: {str(e)[:120]}")


@r.get("/disease/{disease_id}/live", dependencies=[rate("live", 60, 600)])
def disease_live(disease_id: str):
    """Live ClinicalTrials.gov + PubMed lookup (not a saved copy)."""
    need(disease_id, "disease")
    from . import live
    try:
        return live.whats_new(A.nodes[disease_id])
    except Exception as e:
        raise HTTPException(502, f"live lookup failed: {str(e)[:120]}")


@r.get("/clusters/{cid}/matrix")
def cluster_matrix(cid: str, members: int = 14, features: int = 16):
    """Phenotype x disease matrix for one cluster: which recorded features the member diseases share and where they split."""
    if cid not in A.clusters:
        raise HTTPException(404, "cluster not found")
    mem = A.cluster(cid)["members"][:members]
    ids = [m["id"] for m in mem]
    cells, cover = {}, {}
    for did in ids:
        for e in A.adj[did]:
            if e["type"] == "disease_has_phenotype" and e["source"] == did:
                cells.setdefault(did, {})[e["target"]] = {"c": e["confidence"], "t": e["evidence_type"]}
                cover[e["target"]] = cover.get(e["target"], 0) + 1
    # shared but not universal features are the informative ones: weight coverage by rarity, keep features seen in >=2 members
    rank = sorted((p for p, n in cover.items() if n >= 2), key=lambda p: -(min(cover[p], len(ids) - 0.5) * A.nodes[p].get("ic", 1)))[:features]
    return {"cluster": cid, "members": [{"id": m["id"], "label": m["label"]} for m in mem],
            "features": [{"hpo": p, "name": A.nodes[p]["label"], "ic": A.nodes[p].get("ic"), "coverage": cover[p]} for p in rank],
            "cells": {d: {p: cells.get(d, {}).get(p) for p in rank if p in cells.get(d, {})} for d in ids}}


@r.get("/network")
def network():
    """Whole disease network for the cluster view: every disease (sized by centrality) and every symptom-similarity edge. Edges between different clusters are the bridges."""
    nodes = [{"id": n["id"], "label": n["label"], "cluster": n.get("cluster"), "centrality": n.get("centrality", 0), "genes": n.get("genes", [])} for n in A.nodes.values() if n["type"] == "disease"]
    by = {n["id"]: n for n in nodes}
    edges = [{"source": e["source"], "target": e["target"], "score": e["score"], "confidence": e["confidence"], "evidence_type": e["evidence_type"],
              "bridge": by[e["source"]]["cluster"] != by[e["target"]]["cluster"],
              "shared": [f["name"] for f in e.get("shared_phenotypes", [])][:4]}
             for e in A.edges.values() if e["type"] == "similar_to" and e["source"] in by and e["target"] in by]
    return {"nodes": nodes, "edges": edges}


@r.get("/gnn")
def gnn():
    ed = [{"source": e["source"], "target": e["target"], "score": e["score"], "novel": e.get("novel"), "same_cluster": e.get("same_cluster")}
          for e in A.edges.values() if e["type"] == "gnn_predicted"]
    ids = sorted({x for e in ed for x in (e["source"], e["target"])})
    return {"model": A.meta.get("gnn"), "nodes": [{"id": i, "label": A.nodes[i]["label"], "cluster": A.nodes[i].get("cluster")} for i in ids], "edges": ed}


@r.get("/pair")
def pair(a: str, b: str):
    need(a, "disease"); need(b, "disease")
    ov = A.pair_overlap(a, b)
    sim = A.pair_similarity(a, b)
    # Does anything besides the model's score support a predicted link? Said plainly, because the model alone is not evidence.
    corroborated = bool(ov["shared_genes"] or ov["n_shared_features"] >= 3)
    return {"a": A.brief(A.nodes[a]), "b": A.brief(A.nodes[b]), "overlap": ov, "feature_similarity": sim, "corroborated": corroborated,
            "verdict": ("The graph also shows shared genes or features, so this is not only the model's opinion." if corroborated
                        else "Nothing else in the graph supports this link. It rests on the model alone, which does not beat a simple baseline, so treat it as a weak hypothesis.")}


@r.get("/map")
def disease_map():
    """Two-dimensional map of the diseases (from recorded features, not the GNN)."""
    return A.disease_map()


@r.get("/chat/status")
def chat_status():
    from . import chat
    return {"providers": chat.providers(), "hint": chat.setup_hint()}


@r.get("/chat/diagnose", dependencies=[rate("diagnose", 5, 3600)])
def chat_diagnose():
    """Open /api/chat/diagnose in a browser to see, per AI provider, whether a real tool-calling round trip works and where it fails."""
    from . import chat
    return chat.diagnose(A)


@r.post("/chat", dependencies=[rate("chat", 24, 600)])
def chat_post(body: dict = Body(...)):
    """{messages:[{role,content}], mode:'chat'|'symptoms', role: 'leader'|'family'|'scout'|'researcher'|null} -> {answer, how, tools}. Sync def: FastAPI runs it in a worker thread."""
    from . import chat
    msgs = [{"role": m["role"], "content": str(m["content"])[:4000]} for m in body.get("messages", []) if m.get("role") in ("user", "assistant")][-12:]
    tr = body.get("transform")
    if tr:  # {kind:'simpler'|'detail'|'translate', language:'es'...}: rewrite the last assistant answer
        if not msgs or msgs[-1]["role"] != "assistant":
            raise HTTPException(422, "to rewrite, the last message must be the assistant answer")
        try:
            text, how = chat.rewrite(A, msgs[-1]["content"], tr.get("kind"), tr.get("language"))
        except ValueError:
            raise HTTPException(422, "unknown transform or language")
        return {"answer": text, "how": how, "tools": [], "cards": []}
    if not msgs or msgs[-1]["role"] != "user":
        raise HTTPException(422, "last message must be from the user")
    ans, log, how, cards = chat._ask(A, msgs, "symptoms" if body.get("mode") == "symptoms" else "chat", body.get("role"), body.get("reading_level"), body.get("language"))
    return {"answer": ans, "how": how, "tools": [t[0] for t in log], "cards": cards}


app.include_router(r)
app.include_router(r, prefix="/api")

# Built web front end (web/dist locally, /app/web in the Docker image). Mounted last so every API route above wins.
WEB = Path(os.getenv("ATLAS_WEB", ROOT / "web" / "dist"))
if (WEB / "index.html").exists():
    app.mount("/assets", StaticFiles(directory=WEB / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str):
        f = (WEB / path).resolve()
        if path and f.is_file() and WEB.resolve() in f.parents:
            return FileResponse(f)
        return FileResponse(WEB / "index.html")
