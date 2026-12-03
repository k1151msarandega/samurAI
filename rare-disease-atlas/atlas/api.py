"""FastAPI app. Run: uvicorn atlas.api:app --reload --port 8000   (docs at /docs)"""
import os
from pathlib import Path

from fastapi import FastAPI, HTTPException, Query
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


@app.get("/search")
def search(q: str, types: str = Query(None, description="comma list: disease,gene,phenotype,mechanism,patient_group"), limit: int = 10):
    return {"query": q, "results": A.search(q, types.split(",") if types else None, limit)}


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


@app.get("/disease/{disease_id}/action")
def action(disease_id: str, explain: bool = False):
    need(disease_id, "disease")
    r = A.action(disease_id)
    r["plain_language"] = None
    if explain:
        from .llm import explain as llm_explain
        r["plain_language"] = llm_explain(r)
    return r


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
