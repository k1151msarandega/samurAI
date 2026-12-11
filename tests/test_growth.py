import json, subprocess, sys
from pathlib import Path
import numpy as np
from atlas import growth

ROOT = Path(__file__).resolve().parent.parent
G = json.loads((ROOT / "data" / "graph.json").read_text())


def test_disease_text_never_contains_a_gene_symbol():
    texts = growth.disease_texts(G)
    genes = [n["label"] for n in G["nodes"] if n["type"] == "gene"]
    assert len(texts) == 107 and genes
    import re
    leaks = [(d, g) for d, t in texts.items() for g in genes if re.search(rf"\b{re.escape(g)}\b", t)]
    assert leaks == []
    gba = next(i for i, n in enumerate(G["nodes"]) if n["id"] == "MONDO:0009265")
    assert "GBA1" not in texts["MONDO:0009265"] and "Gaucher" in texts["MONDO:0009265"]


def test_split_baseline_matches_the_committed_gnn_evaluation():
    # Same split code as the GNN: our baseline AUCs must equal the ones already published in gnn_eval.json, or the comparison is not like for like.
    rep = growth.evaluate(G, growth.HashingEmbedder(), seeds=(1, 2))
    ref = {s["seed"]: s["baseline"] for s in json.loads((ROOT / "data/remote/gnn_eval.json").read_text())["splits"]}
    assert [r["baseline"] for r in rep["splits"]] == [ref[1], ref[2]]


def test_verdict_rule_rejects_a_useless_embedder_and_accepts_nothing_by_default():
    rnd = np.random.default_rng(0)
    noise = lambda texts: (lambda M: M / np.linalg.norm(M, axis=1, keepdims=True))(rnd.normal(size=(len(texts), 32)))
    noise.name = "noise"
    rep = growth.evaluate(G, noise, seeds=(1, 2, 3))
    assert rep["keep"] is False and "NOT" in rep["verdict"]


def test_propose_is_refused_without_a_passing_eval(tmp_path):
    rep = ROOT / "data/eval/ai_growth.json"
    before = rep.read_text() if rep.exists() else None
    try:
        rep.parent.mkdir(exist_ok=True); rep.write_text(json.dumps({"keep": False, "embedder": "offline-hashing"}))
        r = subprocess.run([sys.executable, str(ROOT / "scripts/ai_growth.py"), "propose"], capture_output=True, text=True)
        assert r.returncode != 0 and "Refusing" in (r.stderr + r.stdout)
    finally:
        rep.write_text(before) if before is not None else rep.unlink()


def test_propose_returns_only_new_links():
    out = growth.propose(G, growth.HashingEmbedder(), threshold=0.3)
    have = {frozenset((e["source"], e["target"])) for e in G["edges"] if e["type"] in ("similar_to", "gnn_predicted")}
    assert all(frozenset((o["source"], o["target"])) not in have and o["evidence_type"] == "text_matched" for o in out)
