#!/usr/bin/env python3
"""Step 1 (part 1): baselines for the PRIMARY task, predicting a disease's curated mechanism class from its symptoms.

Why this target: `mechanism` comes from a hand-curated gene -> mechanism map (atlas/config.py GENE_MECH), not from symptom
similarity. The graph's `cluster` field is Louvain on symptom similarity, so it is circular and is NOT used here.
Leak control: only disease -> phenotype annotations are used as input. No gene, mechanism or cluster edges.
Classes with < MIN_CLASS diseases are merged into "other" (decided from class counts only, before looking at any score).

Folds: stratified k-fold repeated R times, fixed seeds. Every method sees identical folds, so differences are paired.
Run: python scripts/eval_baselines.py [--folds 5 --repeats 10] -> data/remote/eval_mechanism_baselines.json
"""
import argparse, collections, json, math, warnings
from pathlib import Path
import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import f1_score
from sklearn.model_selection import RepeatedStratifiedKFold

warnings.filterwarnings("ignore", category=FutureWarning)   # sklearn 1.10 deprecation notice for LogisticRegression(C=...)
ROOT = Path(__file__).resolve().parent.parent
MIN_CLASS = 5  # smaller mechanism classes (CHOLESTEROL, TARGETING, GLYCOGEN, SULFATASE_ACT) are pooled as "other"


def load(graph_path):
    g = json.loads(Path(graph_path).read_text(encoding="utf-8"))
    dis = sorted([n for n in g["nodes"] if n["type"] == "disease"], key=lambda n: n["id"])
    ids = [n["id"] for n in dis]
    ph = collections.defaultdict(set)
    for e in g["edges"]:
        if e["type"] == "disease_has_phenotype":
            ph[e["source"]].add(e["target"])
    mech = [n["mechanisms"][0] for n in dis]
    cnt = collections.Counter(mech)
    y = np.array([m if cnt[m] >= MIN_CLASS else "other" for m in mech])
    terms = sorted({p for d in ids for p in ph[d]})
    X = np.zeros((len(ids), len(terms)))
    tix = {t: i for i, t in enumerate(terms)}
    for i, d in enumerate(ids):
        for p in ph[d]:
            X[i, tix[p]] = 1
    return ids, X, y, cnt


def ic_jaccard_matrix(X):
    """IC-weighted Jaccard, IC computed over ALL diseases' annotations (label-free, so no fold leakage)."""
    df = X.sum(0); N = len(X)
    ic = -np.log(np.maximum(df, 1) / N) + 1e-9
    W = X * ic
    inter = W @ X.T
    s = W.sum(1)
    union = s[:, None] + s[None, :] - inter
    S = inter / np.maximum(union, 1e-9)
    np.fill_diagonal(S, -1)
    return S


def knn_predict(S, tr, te, y, k, weighted):
    out = []
    for i in te:
        sims = S[i, tr]
        top = np.argsort(-sims)[:k]
        votes = collections.defaultdict(float)
        for j in top:
            votes[y[tr[j]]] += max(sims[j], 1e-6) if weighted else 1.0
        out.append(max(votes, key=votes.get))
    return np.array(out)


def ci95(v):
    v = np.asarray(v); m = v.mean()
    se = v.std(ddof=1) / math.sqrt(len(v))
    return float(m), float(m - 1.96 * se), float(m + 1.96 * se)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--graph", default=str(ROOT / "data/graph.json"))
    ap.add_argument("--folds", type=int, default=5)
    ap.add_argument("--repeats", type=int, default=10)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--out", default=str(ROOT / "data/remote/eval_mechanism_baselines.json"))
    a = ap.parse_args()
    ids, X, y, cnt = load(a.graph)
    S = ic_jaccard_matrix(X)
    print(f"{len(ids)} diseases, {X.shape[1]} symptom terms; classes after pooling: {dict(collections.Counter(y))}")
    methods = {
        "majority_class": None,
        "1-NN symptom similarity": lambda tr, te: knn_predict(S, tr, te, y, 1, False),
        "5-NN weighted symptom similarity": lambda tr, te: knn_predict(S, tr, te, y, 5, True),
        "logistic regression, raw symptom terms": lambda tr, te: LogisticRegression(max_iter=2000, C=1.0).fit(X[tr], y[tr]).predict(X[te]),
    }
    rskf = RepeatedStratifiedKFold(n_splits=a.folds, n_repeats=a.repeats, random_state=a.seed)
    rows = {m: [] for m in methods}
    for f, (tr, te) in enumerate(rskf.split(X, y)):
        for m, fn in methods.items():
            if fn is None:
                maj = collections.Counter(y[tr]).most_common(1)[0][0]; pred = np.array([maj] * len(te))
            else:
                pred = fn(tr, te)
            rows[m].append({"fold": f, "acc": float((pred == y[te]).mean()), "macro_f1": float(f1_score(y[te], pred, average="macro", zero_division=0))})
    summary = {}
    print(f"\n{a.folds}-fold x {a.repeats} repeats = {a.folds * a.repeats} folds (mean [95% CI over folds])")
    for m, r in rows.items():
        acc, f1 = ci95([x["acc"] for x in r]), ci95([x["macro_f1"] for x in r])
        summary[m] = {"acc": acc, "macro_f1": f1}
        print(f"  {m:42s} acc {acc[0]:.3f} [{acc[1]:.3f},{acc[2]:.3f}]   macro-F1 {f1[0]:.3f} [{f1[1]:.3f},{f1[2]:.3f}]")
    Path(a.out).write_text(json.dumps({"classes": dict(collections.Counter(y)), "min_class": MIN_CLASS, "seed": a.seed, "summary": summary, "per_fold": rows}, indent=1))
    print("wrote", a.out)


if __name__ == "__main__":
    main()