#!/usr/bin/env python3
"""Step 3 controls: classifiers on text embeddings ALONE, with no graph and no GNN, on the same folds as eval_baselines.py / eval_gnn.py.
They answer: does the GNN's graph add anything beyond the text?

  symptom-text   : disease vector = mean of the text embeddings of its annotated symptoms -> logistic regression / 5-NN (cosine).
                   Same information the GNN gets in variant B, so this is the fair no-GNN control.
  name-only      : the embedding of the disease LABEL alone -> logistic regression. NOT a fair control: names such as "Mucopolysaccharidosis"
                   state the mechanism outright. Reported only to show how much the name gives away. Never used as model input anywhere.
Logistic regression uses C=10 (embeddings are unit-length, so a larger C than the default), fixed before scoring, not tuned.
Run: python scripts/embed_text.py --encoder minilm && python scripts/eval_text_controls.py --encoder minilm
"""
import argparse, glob, json, math, sys, warnings
from pathlib import Path

import numpy as np

warnings.filterwarnings("ignore")
sys.path.insert(0, str(Path(__file__).resolve().parent))
from eval_baselines import load
from eval_gnn import symptom_terms, tci
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import f1_score
from sklearn.model_selection import RepeatedStratifiedKFold

ROOT = Path(__file__).resolve().parent.parent


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--encoder", default="minilm"); ap.add_argument("--text", default="full")
    ap.add_argument("--graph", default=str(ROOT / "data/graph.json"))
    ap.add_argument("--baselines", default=str(ROOT / "data/remote/eval_mechanism_baselines.json"))
    ap.add_argument("--folds", type=int, default=5); ap.add_argument("--repeats", type=int, default=10)
    ap.add_argument("--out", default=None)
    a = ap.parse_args()
    hits = sorted(glob.glob(str(ROOT / f"data/cache/text_{a.encoder}_{a.text}_*.npz")), key=lambda p: Path(p).stat().st_mtime)
    if not hits:
        raise SystemExit(f"run first: python scripts/embed_text.py --encoder {a.encoder}")
    z = np.load(hits[-1]); V = {i: v for i, v in zip(z["ids"].tolist(), z["vecs"])}
    ids, X, y, _ = load(a.graph)
    terms = symptom_terms(a.graph, ids)
    T = np.stack([V[t] for t in terms])                                  # terms x dim
    Xs = (X @ T) / np.maximum(X.sum(1, keepdims=True), 1)                # mean symptom embedding per disease
    Xs = Xs / (np.linalg.norm(Xs, axis=1, keepdims=True) + 1e-9)
    Xn = np.stack([V[d] for d in ids])                                   # disease label embedding
    Sim = Xs @ Xs.T; np.fill_diagonal(Sim, -1)

    def knn(tr, te, k=5):
        out = []
        for i in te:
            top = np.argsort(-Sim[i, tr])[:k]; votes = {}
            for j in top:
                votes[y[tr[j]]] = votes.get(y[tr[j]], 0) + max(Sim[i, tr[j]], 1e-6)
            out.append(max(votes, key=votes.get))
        return np.array(out)

    methods = {
        "text-only control: mean symptom embedding, logistic regression": lambda tr, te: LogisticRegression(max_iter=3000, C=10).fit(Xs[tr], y[tr]).predict(Xs[te]),
        "text-only control: mean symptom embedding, 5-NN cosine": knn,
        "NAME-ONLY (leaky, for reference): disease label embedding, logistic regression": lambda tr, te: LogisticRegression(max_iter=3000, C=10).fit(Xn[tr], y[tr]).predict(Xn[te]),
    }
    rskf = RepeatedStratifiedKFold(n_splits=a.folds, n_repeats=a.repeats, random_state=0)      # identical to eval_baselines.py
    rows = {m: [] for m in methods}
    for f, (tr, te) in enumerate(rskf.split(X, y)):
        for m, fn in methods.items():
            p = fn(tr, te)
            rows[m].append({"fold": f, "acc": float((p == y[te]).mean()), "macro_f1": float(f1_score(y[te], p, average="macro", zero_division=0))})
    base = json.loads(Path(a.baselines).read_text())["per_fold"] if Path(a.baselines).exists() else {}
    ref = base.get("5-NN weighted symptom similarity")
    summary = {}
    print(f"encoder {a.encoder} ({a.text}); {a.folds}-fold x {a.repeats}")
    for m, r in rows.items():
        s = {"acc": tci([x["acc"] for x in r]), "macro_f1": tci([x["macro_f1"] for x in r])}
        if ref and len(ref) == len(r):
            s["paired_acc_vs_5NN_symptom_similarity"] = tci([x["acc"] - b["acc"] for x, b in zip(r, ref)])
        summary[m] = s
        d = s.get("paired_acc_vs_5NN_symptom_similarity")
        print(f"  {m}\n     acc {s['acc'][0]:.3f} [{s['acc'][1]:.3f},{s['acc'][2]:.3f}]  macro-F1 {s['macro_f1'][0]:.3f}"
              + (f"   vs 5-NN symptom similarity {d[0]:+.3f} [{d[1]:+.3f},{d[2]:+.3f}]" if d else ""))
    out = a.out or str(ROOT / f"data/remote/eval_text_controls_{a.encoder}_{a.text}.json")
    Path(out).write_text(json.dumps({"encoder": a.encoder, "text_cache": Path(hits[-1]).name, "summary": summary, "per_fold": rows}, indent=1))
    print("wrote", out)


if __name__ == "__main__":
    main()
