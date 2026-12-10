#!/usr/bin/env python3
"""Step 5: export the data behind the embedding explorer. One command regenerates every output:  python scripts/export_embeddings.py

THE MODEL is the one that scored best in the evaluation (Steps 1-3b): k-nearest-neighbours on IC-weighted symptom similarity (k=5, similarity-weighted
vote). It has no learned parameters. A GraphSAGE was also evaluated and did NOT beat it (see data/remote/step3_table.md), so no GNN is used here.
  embedding  : each disease's symptom vector, every annotated symptom weighted by its information content (IC = -log(share of diseases with it))
  similarity : IC-weighted Jaccard between two diseases (the same measure eval_baselines.py scored)
  neighbours : the 10 most similar diseases by that similarity
  prediction : mechanism class of the disease from its 5 nearest OTHER diseases (leave-one-out, so a disease never votes for itself)
  map        : PCA on the vectors; t-SNE and UMAP on the distance 1 - similarity. Fixed seeds, parameters recorded in meta.
Mechanism classes are pooled exactly as in the evaluation (classes with < 5 diseases -> "other"). Everything computed here is labelled as predicted/derived.

Writes: data/remote/embeddings.json   data/remote/projector/vectors.tsv + metadata.tsv  (open at https://projector.tensorflow.org/ )
"""
import argparse, collections, datetime, json, sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from eval_baselines import load, ic_jaccard_matrix, MIN_CLASS

ROOT = Path(__file__).resolve().parent.parent
SEED, K, N_NEIGHBOURS = 0, 5, 10
TSNE_PARAMS = dict(perplexity=15, init="random", learning_rate="auto")
UMAP_PARAMS = dict(n_neighbors=10, min_dist=0.3)


def scale(P):
    P = P - P.mean(0, keepdims=True)
    return P / (np.abs(P).max() + 1e-12)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--graph", default=str(ROOT / "data/graph.json"))
    ap.add_argument("--baselines", default=str(ROOT / "data/remote/eval_mechanism_baselines.json"))
    ap.add_argument("--out", default=str(ROOT / "data/remote/embeddings.json"))
    ap.add_argument("--projector-dir", default=str(ROOT / "data/remote/projector"))
    a = ap.parse_args()
    try:
        import umap
    except ImportError:
        raise SystemExit("umap-learn is needed to export the map: pip install umap-learn")
    from sklearn.decomposition import PCA
    from sklearn.manifold import TSNE

    g = json.loads(Path(a.graph).read_text(encoding="utf-8"))
    nodes = {n["id"]: n for n in g["nodes"]}
    ids, X, y, cnt = load(a.graph)
    terms = sorted({e["target"] for e in g["edges"] if e["type"] == "disease_has_phenotype"})
    assert X.shape == (len(ids), len(terms))
    ic = -np.log(np.maximum(X.sum(0), 1) / len(ids)) + 1e-9
    V = X * ic                                                   # embedding: IC-weighted symptom vector
    S = ic_jaccard_matrix(X)                                     # diagonal is -1 (never its own neighbour)
    D = 1.0 - np.where(np.eye(len(ids), dtype=bool), 1.0, S)     # distance; zero on the diagonal
    D = (D + D.T) / 2

    # leave-one-out 5-NN mechanism class
    pred = []
    for i in range(len(ids)):
        top = np.argsort(-S[i])[:K]; votes = collections.defaultdict(float)
        for j in top:
            votes[y[j]] += max(S[i, j], 1e-6)
        pred.append(max(votes, key=votes.get))
    pred = np.array(pred)
    loo_acc = float((pred == y).mean())

    coords = {}
    p3 = PCA(n_components=3, random_state=SEED).fit_transform(V)
    coords["pca2"], coords["pca3"] = scale(p3[:, :2]), scale(p3)
    for d in (2, 3):
        coords[f"tsne{d}"] = scale(TSNE(n_components=d, metric="precomputed", random_state=SEED, **TSNE_PARAMS).fit_transform(D))
        coords[f"umap{d}"] = scale(umap.UMAP(n_components=d, metric="precomputed", random_state=SEED, **UMAP_PARAMS).fit_transform(D))

    mech_label = {n["id"]: n["label"] for n in g["nodes"] if n["type"] == "mechanism"}
    rows = []
    for i, d in enumerate(ids):
        n = nodes[d]; m = n["mechanisms"][0]
        order = [j for j in np.argsort(-S[i]) if j != i][:N_NEIGHBOURS]
        rows.append({"id": d, "label": n["label"], "cluster": n.get("cluster"), "mechanism": m, "mechanism_label": mech_label.get(m, m),
                     "mechanism_class": str(y[i]), "predicted_class": str(pred[i]), "predicted_correct": bool(pred[i] == y[i]),
                     "genes": n.get("genes", []), "n_symptoms": int(X[i].sum()),
                     "vector": [round(float(v), 3) for v in V[i]],
                     "coords": {k: [round(float(x), 4) for x in v[i]] for k, v in coords.items()},
                     "neighbors": [{"id": ids[j], "label": nodes[ids[j]]["label"], "similarity": round(float(S[i, j]), 4)} for j in order]})
    scores = {"leave_one_out_accuracy_on_all_diseases": round(loo_acc, 3), "majority_class_share": round(max(collections.Counter(y).values()) / len(y), 3)}
    bp = Path(a.baselines)
    if bp.exists():
        sm = json.loads(bp.read_text())["summary"]
        scores["cv_5nn_accuracy"] = [round(v, 3) for v in sm["5-NN weighted symptom similarity"]["acc"]]
        scores["cv_majority_accuracy"] = [round(v, 3) for v in sm["majority_class"]["acc"]]
        scores["cv_design"] = "5-fold x 10 repeats, 107 diseases; [mean, low, high] of the 95% interval over folds (understates true uncertainty)"
    tp = ROOT / "data/remote/eval_gnn_tuned_A.json"
    if tp.exists():
        scores["tuned_gnn_cv_accuracy"] = [round(v, 3) for v in json.loads(tp.read_text())["primary_mechanism"]["acc"]]
    meta = {"created": datetime.date.today().isoformat(), "evidence_type": "predicted",
            "model": f"{K}-nearest-neighbours on IC-weighted Jaccard symptom similarity (no learned parameters)",
            "task": "predict a disease's curated mechanism class from its symptoms alone",
            "embedding": "IC-weighted symptom incidence vector", "dim": len(terms), "n": len(ids), "similarity": "IC-weighted Jaccard", "neighbours": N_NEIGHBOURS,
            "classes": {k: int(v) for k, v in collections.Counter(y).items()}, "min_class": MIN_CLASS, "scores": scores,
            "projection_params": {"seed": SEED, "pca": "sklearn PCA on the vectors", "tsne": {**TSNE_PARAMS, "metric": "precomputed distance 1 - similarity"},
                                  "umap": {**UMAP_PARAMS, "metric": "precomputed distance 1 - similarity"}, "coordinates": "centred, scaled so max |value| = 1"},
            "graph_built_at": g["meta"].get("built_at"), "hpo_release": g["meta"].get("hpo_release"),
            "caveat": "Distances in a projection are not real distances. Predicted mechanisms are leave-one-out and are for exploration, not diagnosis."}
    out = Path(a.out); out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({"meta": meta, "vector_terms": terms, "diseases": rows}, ensure_ascii=False), encoding="utf-8")
    pd = Path(a.projector_dir); pd.mkdir(parents=True, exist_ok=True)
    (pd / "vectors.tsv").write_text("\n".join("\t".join(f"{v:.3f}" for v in V[i]) for i in range(len(ids))) + "\n")
    (pd / "metadata.tsv").write_text("id\tlabel\tcluster\tmechanism\tgenes\n" + "\n".join(
        "\t".join([r["id"], r["label"], str(r["cluster"]), r["mechanism_label"], ",".join(r["genes"])]) for r in rows) + "\n", encoding="utf-8")
    print(f"wrote {out} ({len(rows)} diseases, {len(terms)}-d vectors, 6 projections)")
    print(f"wrote {pd}/vectors.tsv and metadata.tsv")
    print(f"leave-one-out accuracy on all diseases: {loo_acc:.3f}  (always-biggest-class: {scores['majority_class_share']})")


if __name__ == "__main__":
    main()
