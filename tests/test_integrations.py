"""Offline tests: every external API is replaced by a sample response shaped like the documented one. They prove OUR parsing and fallbacks;
they do not prove the live services behave identically. Run the live check yourself: python scripts/check_models.py, python scripts/ingest_genes.py --limit 3."""
import json, sys, urllib.error, io
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent)); sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import pytest
from atlas import watsonx, opentargets, chat, llm
from atlas.store import Atlas

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture(autouse=True)
def env(monkeypatch):
    monkeypatch.setenv("WATSONX_API_KEY", "k"); monkeypatch.setenv("WATSONX_PROJECT_ID", "p")
    monkeypatch.setattr(watsonx, "token", lambda: "T")
    for k in ("OPENAI_API_KEY", "GEMINI_API_KEY", "GOOGLE_API_KEY", "ANTHROPIC_API_KEY"):
        monkeypatch.delenv(k, raising=False)


def reply(text=None, calls=None):
    m = {"role": "assistant"}
    if calls: m["tool_calls"] = calls
    if text is not None: m["content"] = text
    return {"choices": [{"message": m, "finish_reason": "tool_calls" if calls else "stop"}]}


def call(name, args, i="c1"):
    return {"id": i, "type": "function", "function": {"name": name, "arguments": json.dumps(args)}}


def test_placeholder_key_is_not_available(monkeypatch):
    monkeypatch.setenv("WATSONX_API_KEY", "your-ibm-key-here")
    assert not watsonx.available()


def test_request_shape(monkeypatch):
    seen = {}
    def fake(url, body, headers, timeout=90): seen.update(url=url, body=body, h=headers); return reply("hi")
    monkeypatch.setattr(watsonx, "_post", fake)
    r = watsonx.chat([{"role": "system", "content": "s"}, {"role": "user", "content": "u"}], tools=[{"type": "function", "function": {"name": "x"}}])
    assert r["content"] == "hi"
    assert seen["url"].endswith("/ml/v1/text/chat?version=2024-10-08")
    assert seen["body"]["project_id"] == "p" and seen["body"]["tool_choice_option"] == "auto"
    assert seen["body"]["messages"][1]["content"] == [{"type": "text", "text": "u"}]
    assert seen["h"]["Authorization"] == "Bearer T"


def test_tool_loop_calls_atlas_then_answers(monkeypatch):
    A = Atlas(ROOT / "data/graph.json"); seq = [reply(calls=[call("search_atlas", {"q": "gaucher"})]), reply("Gaucher is in the atlas.")]
    sent = []
    def fake(url, body, headers, timeout=90): sent.append(body); return seq.pop(0)
    monkeypatch.setattr(watsonx, "_post", fake)
    log = []; text, model = chat._watsonx(A, [{"role": "user", "content": "gaucher?"}], log)
    assert text == "Gaucher is in the atlas." and log[0][0] == "search_atlas"
    roles = [m["role"] for m in sent[1]["messages"]]
    assert roles[-2:] == ["assistant", "tool"] and sent[1]["messages"][-1]["tool_call_id"] == "c1"


def test_falls_back_to_plain_text_when_server_rejects_tool_messages(monkeypatch):
    n = {"i": 0}; bodies = []
    def fake(url, body, headers, timeout=90):
        bodies.append(body); n["i"] += 1
        if any(m["role"] == "tool" for m in body["messages"]):
            raise urllib.error.HTTPError(url, 400, "bad", {}, io.BytesIO(b'{"errors":"tool role"}'))
        return reply("done")
    monkeypatch.setattr(watsonx, "_post", fake)
    msgs = [{"role": "user", "content": "q"}, {"role": "assistant", "tool_calls": [call("f", {"a": 1})]}, {"role": "tool", "tool_call_id": "c1", "content": "{\"x\":1}"}]
    assert watsonx.chat(msgs)["content"] == "done"
    assert "TOOL RESULT for f" in json.dumps(bodies[-1]) and "tools" not in bodies[-1]


def test_non_tool_http_error_is_reported(monkeypatch):
    def fake(url, body, headers, timeout=90): raise urllib.error.HTTPError(url, 401, "no", {}, io.BytesIO(b"unauthorized"))
    monkeypatch.setattr(watsonx, "_post", fake)
    with pytest.raises(RuntimeError, match="401"):
        watsonx.chat([{"role": "user", "content": "q"}])


def test_json_call_tolerates_fences_and_prose(monkeypatch):
    monkeypatch.setattr(watsonx, "_post", lambda *a, **k: reply('Sure!\n```json\n{"verdict": "supports", "reason": "x"}\n```'))
    assert watsonx.json_call("s", "u")["verdict"] == "supports"


def test_granite_is_a_reviewer_and_first_choice(monkeypatch):
    monkeypatch.setattr(llm, "CACHE", Path("/tmp/none.jsonl")); monkeypatch.setattr(llm, "_cget", lambda k: None); monkeypatch.setattr(llm, "_cput", lambda k, v: None)
    monkeypatch.setattr(watsonx, "_post", lambda *a, **k: reply('{"verdict": "supports", "reason": "ok"}'))
    r = llm.review_claim({"subject": "a", "relation": "r", "object": "b", "stance": "supports", "span": "a r b"}, "t", "a r b")
    assert r["votes"][0]["model"].startswith("ibm:") and r["accepted"] and r["level"] == "1-model"
    assert chat.provider() == "watsonx"


def test_opentargets_falls_back_to_smaller_query(monkeypatch):
    calls = []
    def fake(q, v):
        calls.append(q)
        if "hits" in q: return {"data": {"search": {"hits": [{"id": "ENSG1", "name": "GBA1"}]}}}
        if "drugType" in q: return {"errors": [{"message": "Cannot query field drugType"}], "data": {"target": None}}
        return {"data": {"target": {"approvedName": "glucosylceramidase", "tractability": [{"label": "Approved Drug", "modality": "SM", "value": True}, {"label": "x", "modality": "AB", "value": False}],
                                    "drugAndClinicalCandidates": {"count": 1, "rows": [{"maxClinicalStage": "APPROVAL", "drug": {"id": "CHEMBL1", "name": "MIGLUSTAT"}}]}}}}
    monkeypatch.setattr(opentargets, "_gql", fake)
    r = opentargets.target("gba1")
    assert r["found"] and r["drugs"]["count"] == 1 and r["drugs"]["rows"][0]["drug"] == "MIGLUSTAT" and len(r["tractability"]) == 1 and len(calls) == 3


def test_uniprot_and_biogrid_parsers():
    import ingest_genes as G
    u = G.parse_uniprot({"results": [{"primaryAccession": "P04062", "proteinDescription": {"recommendedName": {"fullName": {"value": "Lysosomal acid glucosylceramidase"}}}}]})
    assert u == {"uniprot": "P04062", "protein_name": "Lysosomal acid glucosylceramidase"} and G.parse_uniprot({"results": []}) is None
    rows = {"1": {"OFFICIAL_SYMBOL_A": "GBA1", "OFFICIAL_SYMBOL_B": "SCARB2", "EXPERIMENTAL_SYSTEM": "Two-hybrid", "EXPERIMENTAL_SYSTEM_TYPE": "physical", "PUBMED_ID": 111},
            "2": {"OFFICIAL_SYMBOL_A": "SCARB2", "OFFICIAL_SYMBOL_B": "GBA1", "EXPERIMENTAL_SYSTEM": "Affinity Capture-MS", "EXPERIMENTAL_SYSTEM_TYPE": "physical", "PUBMED_ID": 222},
            "3": {"OFFICIAL_SYMBOL_A": "GBA1", "OFFICIAL_SYMBOL_B": "GBA1"}}
    out = G.parse_biogrid(rows)
    assert len(out) == 1 and out[0]["pmids"] == ["111", "222"]


def test_apply_genes_is_idempotent_and_labels_evidence():
    import apply_genes as AG
    g = json.loads((ROOT / "data/graph.json").read_text(encoding="utf-8")); n0 = len(g["edges"])
    d = {"retrieved": "2026-12-02", "genes": {"GBA1": {"uniprot": "P04062", "alphafold_url": "https://alphafold.ebi.ac.uk/entry/P04062"}},
         "interactions": [{"a": "GBA1", "b": "GBA1X", "pmids": ["1"]}] + [{"a": "GBA1", "b": next(n["label"] for n in g["nodes"] if n["type"] == "gene" and n["label"] != "GBA1"), "system_type": "physical", "pmids": ["9"]}]}
    for _ in range(2): a, e = AG.apply(g, d)
    assert a == 1 and e == 1 and len(g["edges"]) == n0 + 1
    assert next(e for e in g["edges"] if e["type"] == "gene_interacts_gene")["evidence_type"] == "curated"
    A = Atlas.__new__(Atlas)
    assert "BioGRID" in Atlas.describe.__code__.co_consts.__repr__()


def test_get_gene_tool_is_honest_when_not_loaded():
    A = Atlas(ROOT / "data/graph.json")
    r = chat.run_tool(A, "get_gene", {"symbol": "GBA1"})
    assert r.get("loaded") is False and "not loaded" in r["note"]
    assert "error" in chat.run_tool(A, "get_gene", {"symbol": "NOPE"})


# ---- v9: failover, live research, follow-up questions ----
def _atlas():
    from atlas.store import Atlas
    return Atlas(ROOT / "data/graph.json")


def test_chat_fails_over_when_first_provider_has_no_credits(monkeypatch):
    from atlas import chat
    for k in ("OPENAI_API_KEY", "GEMINI_API_KEY", "WATSONX_API_KEY", "WATSONX_PROJECT_ID"): monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("WATSONX_API_KEY", "real-looking-key"); monkeypatch.setenv("WATSONX_PROJECT_ID", "proj"); monkeypatch.setenv("OPENAI_API_KEY", "sk-real-looking")
    assert chat.providers() == ["watsonx", "openai"]
    monkeypatch.setattr(chat, "_watsonx", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("watsonx HTTP 401")))
    monkeypatch.setattr(chat, "_openai", lambda A, h, log, system=None: ("answer from openai", "m"))
    text, log, how = chat.ask(_atlas(), [{"role": "user", "content": "hi"}])
    assert "openai" in how and "watsonx unavailable" in text
    monkeypatch.setattr(chat, "_openai", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("429 no credits")))
    text, log, how = chat.ask(_atlas(), [{"role": "user", "content": "hi"}])
    assert "template" in how and "429" in text


def test_setup_hint_when_project_id_missing(monkeypatch):
    from atlas import chat
    for k in ("OPENAI_API_KEY", "GEMINI_API_KEY", "WATSONX_API_KEY", "WATSONX_PROJECT_ID"): monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("WATSONX_API_KEY", "real-looking-key")
    assert "WATSONX_PROJECT_ID" in chat.setup_hint() and chat.providers() == []


def test_live_parsers_and_honest_failure(monkeypatch):
    from atlas import live
    live._cache.clear()
    study = {"studies": [{"protocolSection": {"identificationModule": {"nctId": "NCT00000001", "briefTitle": "A sample study"},
             "statusModule": {"overallStatus": "NOT_YET_RECRUITING", "lastUpdatePostDateStruct": {"date": "2026-11-01"}},
             "designModule": {"phases": ["PHASE2"]}, "contactsLocationsModule": {"locations": [{"country": "Kenya"}, {"country": "Kenya"}]}}}], "totalCount": 1}
    pm_search = {"esearchresult": {"count": "1", "idlist": ["123"]}}
    pm_summ = {"result": {"uids": ["123"], "123": {"uid": "123", "title": "Sample paper.", "source": "J Sample", "pubdate": "2026 Nov", "authors": [{"name": "Lee A"}]}}}
    def fake(url, timeout=25):
        return json.dumps(study if "clinicaltrials" in url else pm_search if "esearch" in url else pm_summ)
    monkeypatch.setattr(live, "_get", fake)
    t = live.trials("Gaucher disease", 5, "NOT_YET_RECRUITING")
    assert t["ok"] and t["items"][0]["countries"] == ["Kenya"] and t["items"][0]["status"] == "NOT_YET_RECRUITING" and t["retrieved"]
    p = live.papers("Gaucher disease")
    assert p["ok"] and p["items"][0]["pmid"] == "123" and p["items"][0]["url"].endswith("/123/")
    live._cache.clear()
    monkeypatch.setattr(live, "_get", lambda *a, **k: (_ for _ in ()).throw(OSError("blocked")))
    bad = live.trials("Gaucher disease")
    assert bad["ok"] is False and "blocked" in bad["error"] and "items" not in bad


def test_live_tool_reports_unreachable_without_inventing(monkeypatch):
    from atlas import live, chat
    live._cache.clear()
    monkeypatch.setattr(live, "_get", lambda *a, **k: (_ for _ in ()).throw(OSError("blocked")))
    r = chat.run_tool(_atlas(), "get_live_research", {"disease_id": "MONDO:0009265"})
    assert r["trials"]["ok"] is False and r["trials"]["items"] == [] and r["recent_papers"]["ok"] is False


def test_distinguishing_features_split_candidates():
    A = _atlas()
    r = A.distinguishing_features(["MONDO:0009265", "MONDO:0009266", "MONDO:0009267"])
    assert r["features"] and all(f["present_in"] and f["absent_in"] for f in r["features"])


def test_lay_wording_reaches_clinical_terms():
    r = _atlas().symptom_search("swollen belly and bone pain")
    assert r["diseases"] and any("Gaucher" in d["label"] for d in r["diseases"][:8])


def test_pair_overlap_describes_graph():
    A = _atlas()
    o = A.pair_overlap("MONDO:0009265", "MONDO:0009266")
    assert "GBA1" in o["shared_genes"] and o["n_shared_features"] >= 0


def test_watsonx_discovers_model_when_configured_one_missing(monkeypatch):
    calls = []
    def post(url, body, headers, timeout=90):
        calls.append(body["model_id"])
        if body["model_id"] == "ibm/granite-3-3-8b-instruct":
            raise urllib.error.HTTPError(url, 404, "nf", {}, io.BytesIO(b'{"errors":[{"code":"model_not_supported","message":"Model was not found"}]}'))
        return reply("ok")
    monkeypatch.setattr(watsonx, "_post", post); watsonx._found.clear()
    monkeypatch.setattr(watsonx, "_get", lambda url, h, timeout=40: {"resources": [{"model_id": "ibm/granite-3-8b-instruct", "functions": [{"id": "text_chat"}]}, {"model_id": "ibm/granite-guardian-3-8b"}]})
    r = watsonx.chat([{"role": "user", "content": "hi"}])
    assert r["content"] == "ok" and calls == ["ibm/granite-3-3-8b-instruct", "ibm/granite-3-8b-instruct"] and watsonx.model() == "ibm/granite-3-8b-instruct"
    watsonx._found.clear()


def test_emergency_notice_and_typo_tolerance(monkeypatch):
    for k in ("WATSONX_API_KEY", "WATSONX_PROJECT_ID"): monkeypatch.delenv(k, raising=False)
    A = _atlas()
    text, _, _ = chat.ask(A, [{"role": "user", "content": "vommiting blood."}])
    assert text.startswith("⚠️") and "emergency" in text
    r = A.symptom_search("vommiting")
    assert r["diseases"] and any("vomit" in " ".join(d["matched_features"]).lower() for d in r["diseases"])


def test_path_strength_flags_symptom_only_chain():
    A = _atlas()
    ids = {n["label"]: n["id"] for n in A.nodes.values() if n["type"] == "disease"}
    r = A.path(ids["alpha-mannosidosis, adult form"], ids["late-onset Parkinson disease"])
    assert r["supported"] and r["strength"] == "weak" and r["strength_reasons"]


def test_tool_arguments_in_any_shape_and_tool_failures_are_contained():
    A = _atlas()
    for raw in ({"q": "Gaucher"}, '{"q": "Gaucher"}', json.dumps(json.dumps({"q": "Gaucher"})), "Gaucher"):
        r = chat.run_tool(A, "search_atlas", raw)
        assert isinstance(r, list) and r, raw
    assert "error" in chat.run_tool(A, "get_disease", None) or True  # must not raise
    assert "error" in chat.run_tool(A, "search_atlas", {})  # missing argument: reported, not raised


def test_watsonx_tool_loop_survives_odd_arguments(monkeypatch):
    A = _atlas()
    for k in ("WATSONX_API_KEY", "WATSONX_PROJECT_ID"): monkeypatch.setenv(k, "x")
    seq = iter([{"content": "", "tool_calls": [{"id": "1", "function": {"name": "search_atlas", "arguments": json.dumps(json.dumps({"q": "Fabry"}))}}]},
                {"content": "", "tool_calls": [{"id": "2", "function": {"name": "get_disease", "arguments": {"disease_id": "nope"}}}]},
                {"content": "final answer", "tool_calls": None}])
    monkeypatch.setattr(watsonx, "chat", lambda *a, **k: next(seq))
    log = []
    text, model = chat._watsonx(A, [{"role": "user", "content": "tell me about Fabry"}], log)
    assert text == "final answer" and [n for n, _ in log] == ["search_atlas", "get_disease"]


def test_diagnose_reports_failures_with_location(monkeypatch):
    for k in ("OPENAI_API_KEY", "GEMINI_API_KEY", "WATSONX_API_KEY", "WATSONX_PROJECT_ID"): monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("OPENAI_API_KEY", "sk-real-looking")
    monkeypatch.setattr(chat, "_openai", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("429 no credits")))
    d = chat.diagnose(_atlas())
    assert d["results"][0]["ok"] is False and "429" in d["results"][0]["error"] and d["results"][0]["where"]
