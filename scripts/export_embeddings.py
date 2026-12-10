#!/usr/bin/env python3
"""Step 5: export the data behind the embedding explorer. One command regenerates every output:  python scripts/export_embeddings.py

THE MODEL is the one that scored best in the evaluation (Steps 1-3b): k-nearest-neighbours on IC-weighted symptom similarity (k=5, similarity-weighted
vote). It has no learned parameters. A GraphSAGE was also evaluated and did NOT beat it (see data/remote/step3_table.md), so no GNN is used here.
  embedding  : each disease's symptom vector, every annotated symptom weighted by its information content (IC = -log(share of diseases with it))
  similarity : IC-weighted Jaccard between two diseases (the same measure eval_baselines.py scored)
  neighbours : the 10 most similar diseases by that similarity
  prediction : mechanism class of the disease from its 5 nearest diseases that do NOT share a gene with it (leave-one-gene-out). Diseases of the
               same gene share a mechanism and similar symptoms, so letting them vote inflates accuracy (about 66% vs about 49% when whole genes are held out).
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

    # leave-one-GENE-out 5-NN mechanism class: neighbours sharing a gene with disease i are not allowed to vote
    groups = np.array([(sorted(nodes[d].get("genes", [])) or [d])[0] for d in ids])
    pred = []
    for i in range(len(ids)):
        ok = np.where(groups != groups[i])[0]
        top = ok[np.argsort(-S[i, ok])[:K]]; votes = collections.defaultdict(float)
        for j in top:
            votes[y[j]] += max(S[i, j], 1e-6)
        pred.append(max(votes, key=votes.get))
    pred = np.array(pred)
    loo_acc = float((pred == y).mean())

    # honest cross-validation: whole genes held out, 5 folds x 10 repeats (random_state = repeat number)
    from sklearn.model_selection import StratifiedGroupKFold
    def knn_vote(tr, te):
        out = []
        for i in te:
            top = tr[np.argsort(-S[i, tr])[:K]]; votes = collections.defaultdict(float)
            for j in top:
                votes[y[j]] += max(S[i, j], 1e-6)
            out.append(max(votes, key=votes.get))
        return np.array(out)
    acc_knn, acc_maj = [], []
    for rep in range(10):
        c_knn = c_maj = 0
        for tr, te in StratifiedGroupKFold(5, shuffle=True, random_state=rep).split(np.zeros(len(y)), y, groups):
            c_knn += int((knn_vote(tr, te) == y[te]).sum())
            c_maj += int((y[te] == collections.Counter(y[tr]).most_common(1)[0][0]).sum())
        acc_knn.append(c_knn / len(y)); acc_maj.append(c_maj / len(y))
    def ci(v):
        v = np.asarray(v); se = v.std(ddof=1) / np.sqrt(len(v)); return [round(float(v.mean()), 3), round(float(v.mean() - 1.96 * se), 3), round(float(v.mean() + 1.96 * se), 3)]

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
    scores = {"leave_one_gene_out_accuracy_on_all_diseases": round(loo_acc, 3), "majority_class_share": round(max(collections.Counter(y).values()) / len(y), 3),
              "heldout_gene_5nn_accuracy": ci(acc_knn), "heldout_gene_majority_accuracy": ci(acc_maj),
              "cv_design": "whole genes held out, 5 folds x 10 repeats, 107 diseases; [mean, low, high] of a 95% interval over repeats (understates true uncertainty)"}
    bp = Path(a.baselines)
    if bp.exists():  # for transparency only: ordinary folds let diseases of one gene sit on both sides, which inflates accuracy
        sm = json.loads(bp.read_text())["summary"]
        scores["ordinary_fold_5nn_accuracy_inflated"] = [round(v, 3) for v in sm["5-NN weighted symptom similarity"]["acc"]]
    meta = {"created": datetime.date.today().isoformat(), "evidence_type": "predicted",
            "model": f"{K}-nearest-neighbours on IC-weighted Jaccard symptom similarity (no learned parameters)",
            "task": "predict a disease's curated mechanism class from its symptoms alone",
            "embedding": "IC-weighted symptom incidence vector", "dim": len(terms), "n": len(ids), "similarity": "IC-weighted Jaccard", "neighbours": N_NEIGHBOURS,
            "classes": {k: int(v) for k, v in collections.Counter(y).items()}, "min_class": MIN_CLASS, "scores": scores,
            "projection_params": {"seed": SEED, "pca": "sklearn PCA on the vectors", "tsne": {**TSNE_PARAMS, "metric": "precomputed distance 1 - similarity"},
                                  "umap": {**UMAP_PARAMS, "metric": "precomputed distance 1 - similarity"}, "coordinates": "centred, scaled so max |value| = 1"},
            "graph_built_at": g["meta"].get("built_at"), "hpo_release": g["meta"].get("hpo_release"),
            "caveat": "Distances in a projection are not real distances. Predicted mechanisms ignore diseases that share a gene with the one being predicted, and are for exploration, not diagnosis."}
    out = Path(a.out); out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({"meta": meta, "vector_terms": terms, "diseases": rows}, ensure_ascii=False), encoding="utf-8")
    pd = Path(a.projector_dir); pd.mkdir(parents=True, exist_ok=True)
    (pd / "vectors.tsv").write_text("\n".join("\t".join(f"{v:.3f}" for v in V[i]) for i in range(len(ids))) + "\n")
    (pd / "metadata.tsv").write_text("id\tlabel\tcluster\tmechanism\tgenes\n" + "\n".join(
        "\t".join([r["id"], r["label"], str(r["cluster"]), r["mechanism_label"], ",".join(r["genes"])]) for r in rows) + "\n", encoding="utf-8")
    print(f"wrote {out} ({len(rows)} diseases, {len(terms)}-d vectors, 6 projections)")
    print(f"wrote {pd}/vectors.tsv and metadata.tsv")
    print(f"leave-one-gene-out accuracy on all diseases: {loo_acc:.3f}  (always-biggest-class: {scores['majority_class_share']})")


if __name__ == "__main__":
    main()