"""Routes added for the web front end, and static serving of the built app."""
from fastapi.testclient import TestClient

from atlas.api import app, A, WEB

c = TestClient(app)
GAUCHER = A.search("Gaucher", None, 1)[0]["id"]


def test_api_prefix_mirrors_root_routes():
    assert c.get("/clusters").json() == c.get("/api/clusters").json()


def test_meta_and_diseases():
    m = c.get("/api/meta").json()
    assert m["counts"]["diseases"] == len(c.get("/api/diseases").json())
    assert m["notice"] and m["sources"]


def test_disease_page_bundle():
    p = c.get(f"/api/disease/{GAUCHER}/page").json()
    assert {"disease", "action", "connections", "predictions", "genes", "site_stats"} <= set(p)
    assert p["disease"]["id"] == GAUCHER


def test_disease_page_404():
    assert c.get("/api/disease/NOPE/page").status_code == 404


def test_cluster_matrix_consistent():
    m = c.get("/api/clusters/CL:1/matrix").json()
    ids = {x["id"] for x in m["members"]}
    feats = {f["hpo"] for f in m["features"]}
    assert set(m["cells"]) == ids
    for row in m["cells"].values():
        assert set(row) <= feats  # no cell for a feature that is not a column
    assert all(f["coverage"] >= 2 for f in m["features"])
    assert c.get("/api/clusters/CL:999/matrix").status_code == 404


def test_gnn_graph_matches_meta():
    g = c.get("/api/gnn").json()
    assert len(g["edges"]) == g["model"]["n_predictions"]
    ids = {n["id"] for n in g["nodes"]}
    assert all(e["source"] in ids and e["target"] in ids for e in g["edges"])


def test_chat_validates_and_answers_offline(monkeypatch):
    for k in ("OPENAI_API_KEY", "GEMINI_API_KEY", "GOOGLE_API_KEY", "WATSONX_API_KEY", "IBM_CLOUD_API_KEY"):
        monkeypatch.delenv(k, raising=False)
    assert c.post("/api/chat", json={"messages": []}).status_code == 422
    r = c.post("/api/chat", json={"messages": [{"role": "user", "content": "Tell me about Fabry disease"}]}).json()
    assert r["answer"] and "template" in r["how"]


def test_spa_fallback_and_api_precedence():
    if not (WEB / "index.html").exists():  # front end not built in this environment
        return
    assert "<div id=\"root\">" in c.get("/").text
    assert "<div id=\"root\">" in c.get("/some/deep/link").text      # unknown path -> app shell
    assert c.get("/health").json()["ok"] is True                      # API still wins
    assert c.get("/..%2f..%2fetc/passwd").status_code in (200, 404)  # never serves files outside the web dir
    assert "root:" not in c.get("/..%2f..%2fetc/passwd").text


def test_network_graph_shape():
    r = c.get("/api/network")
    assert r.status_code == 200
    d = r.json()
    ids = {n["id"] for n in d["nodes"]}
    assert d["nodes"] and d["edges"]
    assert all({"id", "label", "cluster", "centrality", "genes"} <= n.keys() for n in d["nodes"])
    for e in d["edges"]:
        assert e["source"] in ids and e["target"] in ids
        assert isinstance(e["bridge"], bool) and e["evidence_type"]
    assert any(e["bridge"] for e in d["edges"])
