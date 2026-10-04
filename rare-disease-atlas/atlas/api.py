"""FastAPI app. Run: uvicorn atlas.api:app --reload --port 8000   (docs at /docs)"""
import json, os
from pathlib import Path

from fastapi import Body, FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware

from .store import Atlas

ROOT = Path(__file__).resolve().parent.parent
A = Atlas(os.getenv("ATLAS_GRAPH", ROOT / "data/graph.json"))

app = FastAPI(title="Rare Disease Atlas engine", version="0.1")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])


def need(i, t=None):
    n = A.nodes.get(i)
    if not n or (t and n["type"] != t):
        raise HTTPException(404, f"{t or 'node'} '{i}' not found")
    return n


@app.get("/health")
def health():
    return {"ok": True, "meta": A.meta}


@app.get("/sources")
def sources():
    from .sources import SOURCES
    return {"sources": SOURCES}


@app.get("/search")
def search(q: str, types: str = Query(None, description="comma list: disease,gene,phenotype,mechanism,patient_group"), limit: int = 10):
    return {"query": q, "results": A.search(q, types.split(",") if types else None, limit)}


@app.get("/search/symptoms")
def search_symptoms(q: str, limit: int = 12):
    """Conditions whose HPO annotations mention the typed features, rarer features weigh more. Research annotation, not diagnosis."""
    return A.symptom_search(q, min(limit, 30))


@app.get("/target/{symbol}")
def target(symbol: str):
    """Live Open Targets lookup for a gene (tractability + known drugs). Returns 502 with the error if the service is unreachable."""
    from . import opentargets
    try:
        return opentargets.target(symbol)
    except Exception as e:
        raise HTTPException(502, f"Open Targets unreachable: {str(e)[:120]}")


@app.get("/node/{node_id}")
def get_node(node_id: str):
    n = need(node_id)
    return {"node": n, "edges": [A.edge_out(e) for e in sorted(A.adj[node_id], key=lambda e: -e["confidence"])[:60]]}


@app.get("/disease/{disease_id}")
def disease(disease_id: str):
    need(disease_id, "disease")
    return A.disease(disease_id)


@app.get("/disease/{disease_id}/connections")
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


@app.get("/disease/{disease_id}/action")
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


@app.get("/disease/{disease_id}/predictions")
def predictions(disease_id: str, limit: int = 8):
    need(disease_id, "disease")
    return {"disease": A.brief(A.nodes[disease_id]), "model": A.meta.get("gnn"), "predictions": A.predictions(disease_id, limit)}


@app.get("/disease/{disease_id}/sites")
def sites(disease_id: str, country: str = None, limit: int = 12):
    need(disease_id, "disease")
    return A.sites(disease_id, country, limit)


@app.get("/disease/{disease_id}/site-stats")
def site_stats(disease_id: str):
    need(disease_id, "disease")
    return A.site_stats(disease_id)


@app.get("/disease/{disease_id}/prevalence")
def prevalence(disease_id: str):
    n = need(disease_id, "disease")
    return {"disease": A.brief(n), "prevalence": n.get("prevalence", []), "available": "prevalence" in n}


@app.get("/graph")
def graph(center: str, depth: int = 1, limit: int = 80):
    need(center)
    return A.graph(center, min(depth, 3), min(limit, 200))


@app.get("/path")
def path(src: str, dst: str):
    need(src); need(dst)
    return A.path(src, dst)


@app.get("/clusters")
def clusters():
    return [{k: c[k] for k in ("id", "label", "size", "dominant_mechanism", "top_genes")} for c in A.clusters.values()]


@app.get("/clusters/{cid}")
def cluster(cid: str):
    if cid not in A.clusters:
        raise HTTPException(404, "cluster not found")
    return A.cluster(cid)


@app.get("/mechanisms")
def mechanisms():
    return [A.brief(n) for n in A.nodes.values() if n["type"] == "mechanism"]


@app.get("/mechanism/{mech_id}/scout")
def scout(mech_id: str):
    need(mech_id, "mechanism")
    return {"mechanism": A.brief(A.nodes[mech_id]), "clusters": A.scout(mech_id)}


@app.get("/overlaps")
def overlaps(cross_cluster_only: bool = True):
    r = [o for o in A.overlaps if o["cross_cluster"] or not cross_cluster_only]
    return {"note": "Investigators/organisations tied to more than one disease; names are string-matched, not disambiguated.",
            "available": bool(A.overlaps), "overlaps": r[:100]}


@app.post("/peer-review")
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
