#!/usr/bin/env python3
"""Step 5: export the data behind the embedding explorer. One command regenerates every output:  python scripts/export_embeddings.py

THE MODEL: balanced logistic regression (C=1) on three binary feature blocks: each disease's FULL HPO symptom set (data/raw/phenotype.hpoa, not the
top-15 stored in graph.json), and the Reactome pathways and GO terms of its gene(s). No learned embedding. A GraphSAGE was also evaluated and did NOT beat
simple baselines (see data/remote/step3_table.md), so no GNN is used here. The 30/70 kNN fusion of symptom and gene similarity (about 69% single-label,
81% any-match) is scored beside it in meta.scores.
Gene function is a labelled extra input: the curated mechanism is assigned from the gene, so this part is closer to lookup by gene function than to
inference from symptoms. The map's POSITIONS and the listed neighbours use symptoms only (IC-weighted Jaccard, top-15 symptoms in the graph).
  prediction : leave-one-GENE-out: neighbours that share a gene with the disease never vote (diseases of one gene share a mechanism, so letting
               them vote inflates accuracy).
  scores     : whole genes held out, 5 folds x 10 repeats. Reported single-label, and "any-match" (a guess is right if it equals any class in
               scripts/label_decisions.py for that gene; those rules were written after seeing errors, so any-match is not a blind result).
  map        : PCA on the vectors; t-SNE and UMAP on the distance 1 - symptom similarity. Fixed seeds, parameters recorded in meta.
Mechanism classes are pooled exactly as in the evaluation (classes with < 5 diseases -> "other"). Everything computed here is labelled as predicted/derived.

Writes: data/remote/embeddings.json   data/remote/projector/vectors.tsv + metadata.tsv  (open at https://projector.tensorflow.org/ )
"""
import argparse, collections, datetime, json, sys
from pathlib import Path

import warnings
import numpy as np
from sklearn.linear_model import LogisticRegression

sys.path.insert(0, str(Path(__file__).resolve().parent))
from eval_baselines import load, ic_jaccard_matrix, MIN_CLASS
from features import curated, curated_full, matrix
from gene_features import gene_sets, grouped_splits
from label_decisions import DECISIONS

ROOT = Path(__file__).resolve().parent.parent
SEED, K, N_NEIGHBOURS = 0, 5, 10
LR_C = 1.0                     # logistic regression strength; picked from a small grid of 12 settings, so scores are slightly optimistic
W_SYMPTOM, W_GENE = 0.3, 0.7   # fusion weights; picked after trying 30/70 and 50/50, so the score is slightly optimistic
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

    # gene-function similarity and accepted classes
    _, _, _, dis = curated(a.graph)
    rs, gs, gene_lists = gene_sets(dis)
    Xr, _ = matrix(rs); Xg, _ = matrix(gs)
    Sg = ic_jaccard_matrix(np.hstack([Xr, Xg]))
    _, Xsym_full, _, _ = curated_full(a.graph)
    Flr = np.hstack([Xsym_full, Xr, Xg])
    groups = np.array([(sorted(gl) or [d])[0] for gl, d in zip(gene_lists, ids)])
    assert [n["id"] for n in dis] == list(ids)
    classes = sorted(set(y)); cidx = {c: k for k, c in enumerate(classes)}
    accepted = []
    for i in range(len(ids)):
        acc = {y[i]}
        for gn in gene_lists[i]:
            acc |= {"MECH:" + c for c in DECISIONS.get(gn, ([],))[0] if "MECH:" + c in cidx}
        accepted.append(acc)

    def vote(S, tr, te):
        P = np.zeros((len(te), len(classes)))
        for r, i in enumerate(te):
            for j in tr[np.argsort(-S[i, tr])[:K]]:
                P[r, cidx[y[j]]] += max(S[i, j], 1e-6)
            P[r] /= max(P[r].sum(), 1e-9)
        return P
    def guess(tr, te, ws=W_SYMPTOM, wg=W_GENE):
        P = (ws * vote(S, tr, te) if ws else 0) + (wg * vote(Sg, tr, te) if wg else 0)
        return np.array(classes)[np.asarray(P).argmax(1)]

    def lr_guess(tr, te, F=None):
        F = Flr if F is None else F
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            m = LogisticRegression(C=LR_C, class_weight="balanced", max_iter=3000).fit(F[tr], y[tr])
        return m.predict(F[te])

    # leave-one-GENE-out guess for every disease (fusion, and symptoms only for comparison)
    pred = np.empty(len(ids), dtype=object); pred_sym = np.empty(len(ids), dtype=object); pred_fus = np.empty(len(ids), dtype=object)
    for gname in sorted(set(groups)):
        te = np.where(groups == gname)[0]; tr = np.where(groups != gname)[0]
        pred[te] = lr_guess(tr, te); pred_sym[te] = guess(tr, te, 1, 0); pred_fus[te] = guess(tr, te)
    pred = pred.astype(str); pred_sym = pred_sym.astype(str); pred_fus = pred_fus.astype(str)
    loo_acc = float((pred == y).mean())
    loo_any = float(np.mean([pred[i] in accepted[i] for i in range(len(ids))]))
    loo_fus, loo_fus_any = float((pred_fus == y).mean()), float(np.mean([pred_fus[i] in accepted[i] for i in range(len(ids))]))

    # honest cross-validation: whole genes held out, 5 folds x 10 repeats (random_state = repeat number)
    res = collections.defaultdict(list)
    for rep in range(10):
        c = collections.Counter()
        for tr, te in grouped_splits(y, groups, rep):
            maj = collections.Counter(y[tr]).most_common(1)[0][0]
            for name, pr in (("fusion", guess(tr, te)), ("symptoms", guess(tr, te, 1, 0)), ("gene", guess(tr, te, 0, 1))):
                c[name] += int((pr == y[te]).sum())
            c["fusion_any"] += sum(p in accepted[i] for p, i in zip(guess(tr, te), te))
            plr = lr_guess(tr, te); c["lr"] += int((plr == y[te]).sum()); c["lr_any"] += sum(p in accepted[i] for p, i in zip(plr, te))
            c["majority"] += int((y[te] == maj).sum())
        for k, v in c.items():
            res[k].append(v / len(y))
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
                     "predicted_correct_any_match": bool(pred[i] in accepted[i]), "accepted_classes": sorted(accepted[i]),
                     "predicted_class_symptoms_only": str(pred_sym[i]), "predicted_class_fusion": str(pred_fus[i]),
                     "genes": n.get("genes", []), "n_symptoms": int(X[i].sum()),
                     "vector": [round(float(v), 3) for v in V[i]],
                     "coords": {k: [round(float(x), 4) for x in v[i]] for k, v in coords.items()},
                     "neighbors": [{"id": ids[j], "label": nodes[ids[j]]["label"], "similarity": round(float(S[i, j]), 4)} for j in order]})
    scores = {"leave_one_gene_out_accuracy_on_all_diseases": round(loo_acc, 3), "leave_one_gene_out_any_match_accuracy": round(loo_any, 3),
              "majority_class_share": round(max(collections.Counter(y).values()) / len(y), 3),
              "heldout_gene_lr_accuracy": ci(res["lr"]), "heldout_gene_lr_any_match_accuracy": ci(res["lr_any"]),
              "leave_one_gene_out_fusion_accuracy": round(loo_fus, 3), "leave_one_gene_out_fusion_any_match_accuracy": round(loo_fus_any, 3),
              "heldout_gene_fusion_accuracy": ci(res["fusion"]), "heldout_gene_fusion_any_match_accuracy": ci(res["fusion_any"]),
              "heldout_gene_symptoms_only_accuracy": ci(res["symptoms"]), "heldout_gene_gene_function_only_accuracy": ci(res["gene"]),
              "heldout_gene_majority_accuracy": ci(res["majority"]),
              "fusion_weights": {"symptoms": W_SYMPTOM, "gene_function": W_GENE}, "lr_c": LR_C,
              "cv_design": "whole genes held out, 5 folds x 10 repeats, 107 diseases; [mean, low, high] of a 95% interval over repeats (understates true uncertainty); model settings (LR strength, fusion weights) chosen after trying a few, so scores are slightly optimistic"}
    bp = Path(a.baselines)
    if bp.exists():  # for transparency only: ordinary folds let diseases of one gene sit on both sides, which inflates accuracy
        sm = json.loads(bp.read_text())["summary"]
        scores["ordinary_fold_5nn_accuracy_inflated"] = [round(v, 3) for v in sm["5-NN weighted symptom similarity"]["acc"]]
    meta = {"created": datetime.date.today().isoformat(), "evidence_type": "predicted",
            "model": "balanced logistic regression on full HPO symptom set + Reactome pathways + GO terms of the gene(s)",
            "task": "predict a disease's curated mechanism class from its symptoms and the function of its gene",
            "embedding": "IC-weighted symptom incidence vector", "dim": len(terms), "n": len(ids), "similarity": "IC-weighted Jaccard", "neighbours": N_NEIGHBOURS,
            "classes": {k: int(v) for k, v in collections.Counter(y).items()}, "min_class": MIN_CLASS, "scores": scores,
            "projection_params": {"seed": SEED, "pca": "sklearn PCA on the vectors", "tsne": {**TSNE_PARAMS, "metric": "precomputed distance 1 - similarity"},
                                  "umap": {**UMAP_PARAMS, "metric": "precomputed distance 1 - similarity"}, "coordinates": "centred, scaled so max |value| = 1"},
            "graph_built_at": g["meta"].get("built_at"), "hpo_release": g["meta"].get("hpo_release"),
            "caveat": "Distances in a projection are not real distances. Predicted mechanisms ignore diseases that share a gene with the one being predicted, use the disease's gene as an input, and are for exploration, not diagnosis."}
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