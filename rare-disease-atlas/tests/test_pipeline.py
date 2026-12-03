import json, subprocess, sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from atlas import llm
from atlas.store import Atlas


@pytest.fixture
def panel(monkeypatch, tmp_path):
    monkeypatch.setattr(llm, "CACHE", tmp_path / "c.jsonl"); monkeypatch.setattr(llm, "_cache", None)
    monkeypatch.setattr(llm, "openai_available", lambda: True)
    monkeypatch.setattr(llm, "gemini_available", lambda: True)
    monkeypatch.setattr(llm, "claude_available", lambda: False)
    return monkeypatch


def test_claim_needs_every_reviewer(panel):
    panel.setattr(llm, "call_json", lambda m, s, u, sc, n: {"verdict": "supports", "reason": "ok"})
    panel.setattr(llm, "gemini_json", lambda s, u: {"verdict": "supports", "reason": "ok"})
    c = {"subject": "a", "relation": "r", "object": "b", "stance": "supports", "span": "x"}
    r = llm.review_claim(c, "t", "abs")
    assert r["accepted"] and r["level"] == "2-model" and {v["model"].split(":")[0] for v in r["votes"]} == {"openai", "google"}
    panel.setattr(llm, "gemini_json", lambda s, u: {"verdict": "unsupported", "reason": "no"})
    assert not llm.review_claim(c, "t", "abs")["accepted"]


def test_failed_reviewer_never_counts_as_agreement(panel):
    panel.setattr(llm, "call_json", lambda m, s, u, sc, n: {"verdict": "supports", "reason": ""})
    def boom(s, u): raise RuntimeError("quota")
    panel.setattr(llm, "gemini_json", boom)
    r = llm.review_claim({"subject": "a", "relation": "r", "object": "b", "stance": "supports", "span": "x"}, "t", "a")
    assert r["level"] == "1-model" and any(v["verdict"] == "error" for v in r["votes"])


def test_explain_revises_when_flagged(panel):
    texts = iter(["bad draft", "good draft"])
    panel.setattr(llm, "write_text", lambda s, u: next(texts))
    calls = {"n": 0}
    def rev(s, u):
        calls["n"] += 1
        return {"verdict": "flagged", "unsupported_statements": ["x"]} if "bad draft" in u else {"verdict": "ok", "unsupported_statements": []}
    panel.setattr(llm, "call_json", lambda m, s, u, sc, n: rev(s, u))
    panel.setattr(llm, "gemini_json", lambda s, u: rev(s, u))
    A = Atlas(ROOT / "data/graph.json")
    d = next(n["id"] for n in A.nodes.values() if n["type"] == "disease")
    x = llm.explain(A.action(d))
    assert x["text"] == "good draft" and x["status"] == "verified_after_revision" and x["first_pass_flagged"]


@pytest.mark.skipif(not (ROOT / "data/raw/phenotype.hpoa").exists(), reason="needs raw HPO files: run python scripts/fetch_raw.py first (needs internet)")
def test_full_build_with_remote_layers(tmp_path):
    g = json.loads((ROOT / "data/graph.json").read_text(encoding="utf-8"))
    ds = [n for n in g["nodes"] if n["type"] == "disease"]
    d1, d2 = ds[0], ds[1]
    rem = tmp_path / "remote"; rem.mkdir()
    (rem / "trials.json").write_text(json.dumps([{"nct": "NCT00000001", "title": "ERT trial", "status": "RECRUITING", "phase": "PHASE3", "sponsor": "Acme", "query": "q",
        "disease_ids": [d1["id"]], "interventions": ["x"], "locations": [
            {"facility": "Charité", "city": "Berlin", "country": "Germany", "status": "RECRUITING", "lat": 52.5, "lon": 13.4},
            {"facility": "Wits", "city": "Johannesburg", "country": "South Africa", "status": "RECRUITING", "lat": -26.2, "lon": 28.0}]}]))
    (rem / "gnn_predictions.json").write_text(json.dumps({"model": {"test_auc": 0.9, "baseline_auc": 0.75, "method": "m"}, "predictions": [{"source": d1["id"], "target": d2["id"], "score": 0.8, "novel": True}]}))
    (rem / "prevalence.json").write_text(json.dumps({d1["id"]: [{"region": "Europe", "class": "1-9 / 100 000", "type": "Point prevalence"}]}))
    (rem / "patient_groups_live.json").write_text(json.dumps([{"name": "Test Foundation", "url": "https://x.org", "regions": ["Africa"], "focus_genes": [], "disease_ids": [d1["id"]], "source_page": "https://dir"}]))
    out = tmp_path / "g.json"
    subprocess.run([sys.executable, "scripts/build_graph.py", "--remote", str(rem), "--out", str(out)], cwd=ROOT, check=True, capture_output=True)
    A = Atlas(out)
    pr = A.predictions(d1["id"]); assert pr and pr[0]["disease"]["id"] == d2["id"] and pr[0]["edge"]["evidence_type"] == "predicted"
    assert A.meta["gnn"]["test_auc"] == 0.9
    assert A.nodes[d1["id"]]["prevalence"][0]["region"] == "Europe"
    s = A.sites(d1["id"], "Germany"); assert s["gap"] is None and s["sites"][0]["city"] == "Berlin"
    z = A.sites(d1["id"], "Zimbabwe")  # Harare gap: nearest is Johannesburg
    assert z["gap"] and z["sites"][0]["city"] == "Johannesburg" and z["sites"][0]["distance_km"] < 1500
    assert any(g_["label"] == "Test Foundation" for g_ in A.groups_for(d1["id"]))


def test_peer_review_endpoint(panel):
    from fastapi.testclient import TestClient
    from atlas.api import app
    panel.setattr(llm, "call_json", lambda m, s, u, sc, n: {"verdict": "supports", "reason": "ok"})
    panel.setattr(llm, "gemini_json", lambda s, u: {"verdict": "supports", "reason": "ok"})
    c = TestClient(app)
    r = c.post("/peer-review", json={"subject": "GBA", "relation": "causes", "object": "Gaucher disease", "evidence": "GBA variants cause Gaucher disease."})
    assert r.status_code == 200 and r.json()["accepted"] and r.json()["level"] == "2-model"
    assert c.post("/peer-review", json={"subject": "a"}).status_code == 422
