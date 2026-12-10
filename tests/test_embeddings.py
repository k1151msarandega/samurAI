"""The embedding explorer's data: data/remote/embeddings.json (from scripts/export_embeddings.py) and the /api/embeddings route."""
import json, math
from pathlib import Path

from fastapi.testclient import TestClient

from atlas.api import A, app

ROOT = Path(__file__).resolve().parent.parent
EMB = json.loads((ROOT / "data/remote/embeddings.json").read_text(encoding="utf-8"))
ROWS = EMB["diseases"]
c = TestClient(app)
DIMS = {"pca2": 2, "pca3": 3, "tsne2": 2, "tsne3": 3, "umap2": 2, "umap3": 3}


def test_one_row_per_disease_and_ids_exist_in_graph():
    graph_ids = {i for i, n in A.nodes.items() if n["type"] == "disease"}
    ids = [r["id"] for r in ROWS]
    assert len(ids) == len(set(ids)) == EMB["meta"]["n"] == len(graph_ids)
    assert set(ids) == graph_ids


def test_vectors_have_right_length_and_are_finite():
    d = len(EMB["vector_terms"])
    assert d == EMB["meta"]["dim"] > 0
    for r in ROWS:
        assert len(r["vector"]) == d and all(math.isfinite(v) for v in r["vector"])
    assert set(EMB["vector_terms"]) <= set(A.nodes)


def test_coordinates_present_finite_and_scaled():
    for r in ROWS:
        assert set(r["coords"]) == set(DIMS)
        for k, n in DIMS.items():
            assert len(r["coords"][k]) == n and all(math.isfinite(v) and abs(v) <= 1.0001 for v in r["coords"][k])


def test_neighbours_are_valid_sorted_and_exclude_self():
    ids = {r["id"] for r in ROWS}
    for r in ROWS:
        nb = r["neighbors"]
        assert len(nb) == EMB["meta"]["neighbours"] == 10
        assert r["id"] not in {x["id"] for x in nb} and {x["id"] for x in nb} <= ids
        s = [x["similarity"] for x in nb]
        assert s == sorted(s, reverse=True) and all(0 <= v <= 1 for v in s)


def test_scores_are_recorded_and_labelled_predicted():
    m = EMB["meta"]
    assert m["evidence_type"] == "predicted" and "not real distances" in m["caveat"]
    sc = m["scores"]
    assert sc["leave_one_gene_out_accuracy_on_all_diseases"] > sc["majority_class_share"]
    assert sc["heldout_gene_fusion_accuracy"][0] > sc["heldout_gene_symptoms_only_accuracy"][0] > sc["heldout_gene_majority_accuracy"][0]
    assert sc["heldout_gene_fusion_any_match_accuracy"][0] >= sc["heldout_gene_fusion_accuracy"][0]


def test_api_route_hides_vectors_by_default():
    j = c.get("/api/embeddings").json()
    assert len(j["diseases"]) == len(ROWS) and "vector" not in j["diseases"][0] and "vector_terms" not in j
    full = c.get("/api/embeddings?vectors=true").json()
    assert len(full["diseases"][0]["vector"]) == len(EMB["vector_terms"])


def test_projector_files_match():
    d = ROOT / "data/remote/projector"
    vec = (d / "vectors.tsv").read_text().strip().split("\n"); meta = (d / "metadata.tsv").read_text(encoding="utf-8").strip().split("\n")
    assert len(vec) == len(ROWS) and len(meta) == len(ROWS) + 1
    assert all(len(v.split("\t")) == len(EMB["vector_terms"]) for v in vec)
    assert meta[0].split("\t") == ["id", "label", "cluster", "mechanism", "genes"]