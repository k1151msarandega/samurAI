import json
from atlas import llm
from atlas.api import app
from fastapi.testclient import TestClient

ABS = "Mutations in GBA1 cause Gaucher disease.  Enzyme replacement therapy reduces spleen volume in patients."


def test_quote_guard_accepts_literal_and_tolerates_whitespace_case_quotes():
    assert llm.verify_quote("enzyme replacement therapy reduces spleen volume", "T", ABS)[0]
    assert llm.verify_quote("Mutations in GBA1 cause\nGaucher disease", "T", ABS)[0]
    assert llm.verify_quote("it’s fine here", "It's fine here today", "x")[0]


def test_quote_guard_rejects_paraphrase_invented_and_empty():
    assert not llm.verify_quote("GBA1 variants lead to Gaucher disease", "T", ABS)[0]      # paraphrase
    assert not llm.verify_quote("Gaucher disease is cured by gene therapy", "T", ABS)[0]   # invented
    assert not llm.verify_quote("", "T", ABS)[0] and not llm.verify_quote("GBA1", "T", ABS)[0]
    assert not llm.verify_quote(" ".join(["word"] * 40), "T", "word " * 40)[0]             # too long to be a span


def test_run_extract_never_reviews_a_claim_with_a_fake_quote(tmp_path, monkeypatch):
    papers = tmp_path / "p.json"; papers.write_text(json.dumps([{"pmid": "1", "title": "A paper", "abstract": ABS}]))
    claims = [{"subject": "GBA1", "subject_type": "gene", "relation": "causes", "object": "Gaucher disease", "object_type": "disease", "stance": "supports", "span": "Mutations in GBA1 cause Gaucher disease"},
              {"subject": "GBA1", "subject_type": "gene", "relation": "cures", "object": "Gaucher disease", "object_type": "disease", "stance": "supports", "span": "GBA1 therapy cures everyone"}]
    reviewed = []
    monkeypatch.setattr(llm, "extract_claims", lambda t, a: claims)
    monkeypatch.setattr(llm, "resolve_term", lambda A, term, typ: "GENE:GBA1" if typ == "gene" else "MONDO:0009265")
    monkeypatch.setattr(llm, "review_claim", lambda c, t, a: reviewed.append(c) or {"accepted": True, "level": "2-model", "votes": []})
    from atlas.api import ROOT
    st = llm.run_extract(papers, ROOT / "data" / "graph.json", tmp_path / "out.json", 5, 1)
    out = json.loads((tmp_path / "out.json").read_text())
    assert len(reviewed) == 1 and reviewed[0]["span"].startswith("Mutations")
    assert len(out["claims"]) == 1 and out["claims"][0]["quote_verified"] is True
    assert out["rejected"][0]["rejected_by"] == "quote_guard"


def test_claims_endpoint_is_honest_when_nothing_is_loaded():
    j = TestClient(app).get("/api/disease/MONDO:0009265/claims").json()
    assert j["claims"] == [] and j["loaded"] is False and "hypothesis" in j["label"]
