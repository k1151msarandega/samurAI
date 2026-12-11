"""Run: pytest -q   (needs data/graph.json from scripts/build_graph.py)"""
from fastapi.testclient import TestClient
from atlas.api import app

c = TestClient(app)


def test_journey():
    assert c.get("/health").json()["ok"]
    r = c.get("/search", params={"q": "Batten disease"}).json()["results"]
    assert r, "synonym search should resolve Batten disease"
    d = next(x for x in c.get("/search", params={"q": "Tay-Sachs", "types": "disease"}).json()["results"])
    act = c.get(f"/disease/{d['id']}/action").json()
    assert act["headline"] and act["coverage"]["sources_loaded"]
    conn = c.get(f"/disease/{d['id']}/connections").json()["connections"]
    assert conn and conn[0]["edge"]["explanation"]
    assert c.get("/graph", params={"center": d["id"]}).json()["nodes"]
    assert c.get("/clusters").json()
    p = c.get("/path", params={"src": d["id"], "dst": conn[0]["disease"]["id"]}).json()
    assert "supported" in p
