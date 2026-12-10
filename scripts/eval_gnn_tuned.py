#!/usr/bin/env python3
"""Step 3b: a REGULARISED GraphSAGE for the mechanism task, with all tuning done by nested cross-validation.

Why: the diagnostic showed variant A memorises its ~86 training diseases (train accuracy 1.00 by epoch 50, held-out ~0.55, unstable later).
This script tries the recipe declared in advance (nothing here was chosen after looking at a score):
  1. regularise + stabilise : weight decay, dropout and learning rate picked by inner CV; predictions averaged over 5 seeds
  2. fewer free parameters  : hidden size 32 instead of 64 (fixed, not tuned)
  3. epoch chosen properly  : the number of epochs is picked on inner validation folds, never on the scored fold
Nested protocol, per OUTER fold (the same 50 folds as eval_baselines.py / eval_gnn.py):
  inner 3-fold stratified CV on the OUTER TRAINING diseases only -> pick (weight decay, dropout, lr, epochs) with the best mean inner accuracy
  -> retrain on the whole outer training set, 5 seeds, average softmax -> predict the outer test fold ONCE.
Grid (8 configs x up to 150 epochs, checked every 10): weight decay {1e-4, 1e-2} x dropout {0.2, 0.6} x lr {0.01, 0.003}.
Only the primary (mechanism) task is run. Same input graphs/features as eval_gnn.py variants A-D.
Run: python scripts/eval_gnn_tuned.py --variant A            (about 15-30 min on a laptop; --quick for a smoke test)
     python scripts/eval_gnn_tuned.py --variant B --encoder sapbert
"""
import argparse, collections, itertools, json, sys, warnings
from pathlib import Path

import numpy as np

warnings.filterwarnings("ignore")
sys.path.insert(0, str(Path(__file__).resolve().parent))
from eval_gnn import (ROOT, VARIANTS, SageNet, load, load_text, mech_graph, tci, torch, F, RepeatedStratifiedKFold, f1_score)
from sklearn.model_selection import StratifiedKFold

GRID = [dict(wd=wd, drop=dr, lr=lr) for wd, dr, lr in itertools.product((1e-4, 1e-2), (0.2, 0.6), (0.01, 0.003))]
DIM, MAX_EP, EVERY, N_SEEDS, INNER = 32, 150, 10, 5, 3


def make_net(G, n_cls, cfg):
    ei, tid, mask, n_dis, n_all, feat, has = G
    net = SageNet(n_all, 2, tid, mask, DIM, out=n_cls, feat=feat, txt_mask=has, p_drop=cfg["drop"])
    return net, torch.optim.Adam(net.parameters(), lr=cfg["lr"], weight_decay=cfg["wd"])


def logits_of(net, G):
    ei, _, _, n_dis, _, _, _ = G
    return net.head(net(ei)[:n_dis])


def curve(G, yt, n_cls, tr, va, cfg, seed):
    """accuracy on `va` after every EVERY epochs of training on `tr`."""
    torch.manual_seed(seed)
    net, opt = make_net(G, n_cls, cfg); tr_t = torch.tensor(tr); out = []
    for ep in range(1, MAX_EP + 1):
        net.train(); loss = F.cross_entropy(logits_of(net, G)[tr_t], yt[tr_t]); opt.zero_grad(); loss.backward(); opt.step()
        if ep % EVERY == 0:
            net.eval()
            with torch.no_grad():
                out.append(float((logits_of(net, G).argmax(1).numpy()[va] == yt.numpy()[va]).mean()))
    return out


def fit_predict(G, yt, n_cls, tr, te, cfg, epochs, seed0):
    probs = 0
    for k in range(N_SEEDS):
        torch.manual_seed(seed0 + k)
        net, opt = make_net(G, n_cls, cfg); tr_t = torch.tensor(tr)
        for _ in range(epochs):
            net.train(); loss = F.cross_entropy(logits_of(net, G)[tr_t], yt[tr_t]); opt.zero_grad(); loss.backward(); opt.step()
        net.eval()
        with torch.no_grad():
            probs = probs + torch.softmax(logits_of(net, G), 1).numpy()[te]
    return probs.argmax(1)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--graph", default=str(ROOT / "data/graph.json"))
    ap.add_argument("--train-graph", default=str(ROOT / "data/remote/train_graph.json"))
    ap.add_argument("--baselines", default=str(ROOT / "data/remote/eval_mechanism_baselines.json"))
    ap.add_argument("--variant", choices=list(VARIANTS), default="A")
    ap.add_argument("--encoder", default="minilm"); ap.add_argument("--text", default="full")
    ap.add_argument("--folds", type=int, default=5); ap.add_argument("--repeats", type=int, default=10)
    ap.add_argument("--dim", type=int, default=64)   # unused here (DIM=32 is fixed); kept so eval_gnn.mech_graph's namespace is complete
    ap.add_argument("--out", default=None)
    ap.add_argument("--quick", action="store_true")
    a = ap.parse_args()
    global MAX_EP
    if a.quick:
        a.repeats, MAX_EP = 1, 30
    use_text, _ = VARIANTS[a.variant]
    tag = a.variant if not use_text else f"{a.variant}_{a.encoder}_{a.text}"
    text, text_file = load_text(a.encoder, a.text) if use_text else (None, None)
    ids, X, y, _ = load(a.graph)
    classes = sorted(set(y)); y_idx = np.array([classes.index(c) for c in y]); yt = torch.tensor(y_idx)
    G = mech_graph(ids, X, a, text)
    rskf = RepeatedStratifiedKFold(n_splits=a.folds, n_repeats=a.repeats, random_state=0)       # identical outer folds
    rows, chosen = [], []
    print(f"TUNED variant {tag}: nested CV, {len(GRID)} configs x {MAX_EP} epochs, inner {INNER}-fold, {N_SEEDS}-seed ensemble, dim {DIM}")
    for f, (tr, te) in enumerate(rskf.split(X, y)):
        inner = StratifiedKFold(INNER, shuffle=True, random_state=f)
        curves = np.zeros((len(GRID), MAX_EP // EVERY))
        for ci, cfg in enumerate(GRID):
            for k, (itr, iva) in enumerate(inner.split(tr, y[tr])):
                curves[ci] += np.array(curve(G, yt, len(classes), tr[itr], tr[iva], cfg, 5000 + f * 10 + k)) / INNER
        ci, ei_ = np.unravel_index(curves.argmax(), curves.shape)       # first maximum: deterministic tie-break
        cfg, epochs = GRID[ci], (ei_ + 1) * EVERY
        pred = fit_predict(G, yt, len(classes), tr, te, cfg, epochs, 9000 + f * 10)
        rows.append({"fold": f, "acc": float((pred == y_idx[te]).mean()), "macro_f1": float(f1_score(y_idx[te], pred, average="macro", zero_division=0))})
        chosen.append({**cfg, "epochs": int(epochs), "inner_acc": float(curves.max())})
        if (f + 1) % 5 == 0 or f == 0:
            print(f"  outer fold {f + 1}: acc so far {np.mean([r['acc'] for r in rows]):.3f}   last choice {chosen[-1]}", flush=True)
    res = {"acc": tci([r["acc"] for r in rows]), "macro_f1": tci([r["macro_f1"] for r in rows]), "per_fold": rows, "chosen_per_fold": chosen,
           "recipe": {"dim": DIM, "grid": GRID, "max_epochs": MAX_EP, "inner_folds": INNER, "seeds": N_SEEDS}}
    bp = Path(a.baselines)
    if bp.exists():
        res["paired_vs_baselines"] = {m: {"acc_diff": tci([r["acc"] - b["acc"] for r, b in zip(rows, br)])}
                                      for m, br in json.loads(bp.read_text())["per_fold"].items() if len(br) == len(rows)}
    ref = ROOT / "data/remote/eval_gnn_results.json"
    if ref.exists() and not a.quick:
        A = json.loads(ref.read_text())["primary_mechanism"]["per_fold"]
        res["paired_vs_untuned_A"] = {"acc_diff": tci([r["acc"] - b["acc"] for r, b in zip(rows, A)])}
    print(f"\n  TUNED GNN {tag}: acc {res['acc'][0]:.3f} [{res['acc'][1]:.3f},{res['acc'][2]:.3f}]  macro-F1 {res['macro_f1'][0]:.3f}")
    for m, d in res.get("paired_vs_baselines", {}).items():
        x = d["acc_diff"]; print(f"    paired acc diff vs {m:42s} {x[0]:+.3f} [{x[1]:+.3f},{x[2]:+.3f}]")
    if "paired_vs_untuned_A" in res:
        x = res["paired_vs_untuned_A"]["acc_diff"]; print(f"    paired acc diff vs untuned variant A {x[0]:+.3f} [{x[1]:+.3f},{x[2]:+.3f}]")
    c = collections.Counter((d["wd"], d["drop"], d["lr"]) for d in chosen)
    print("  configs chosen (wd, dropout, lr): count ->", dict(c.most_common(4)), "; median epochs", int(np.median([d["epochs"] for d in chosen])))
    out = a.out or (None if a.quick else str(ROOT / f"data/remote/eval_gnn_tuned_{tag}.json"))
    if out:
        Path(out).write_text(json.dumps({"variant": tag, "text_cache": text_file, "primary_mechanism": res}, indent=1)); print("wrote", out)


if __name__ == "__main__":
    main()
