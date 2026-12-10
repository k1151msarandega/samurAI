#!/usr/bin/env python3
"""Step 1 (part 2): score the CURRENT GNN (variant A: random learned vectors for symptom terms, no hierarchy, no text)
on the same folds as scripts/eval_baselines.py.

PRIMARY   disease -> mechanism class. Same labels, same RepeatedStratifiedKFold(seed 0) as eval_baselines.py, so fold i here is fold i there.
          Input graph = disease--symptom edges ONLY (undirected). No gene, mechanism or cluster edges, so the label cannot be read off the graph.
          Test diseases stay in the graph (transductive) but their labels are never used. Epochs are fixed up front (no best-epoch picking).
SECONDARY gene -> disease links, N random splits (default 20) via train_gnn.prepare(); mean and 95% interval, labelled LOW-POWERED
          (each split has ~11 test links). Epochs fixed, no checkpoint picked on a validation set.
          The 'val' links of prepare() are simply held out and unused, to keep splits identical to the old protocol.

Hyper-parameters (dim 64, lr 0.01, wd 1e-4, dropout 0.2, epochs) are fixed here BEFORE scoring and were not tuned on any scored fold.
Run: python scripts/eval_baselines.py && python scripts/eval_gnn.py      (add --quick for a fast smoke test)
Writes data/remote/eval_gnn_results.json
"""
import argparse, collections, json, math, random, sys, warnings
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from eval_baselines import load            # labels, symptom matrix, class pooling
import train_gnn as TG                  # numpy-only helpers (torch is imported lazily inside train_gnn.main)
from train_gnn import prepare, auc, MP_TYPES
HIER_TYPES = ("phenotype_is_a", "disease_has_phenotype_inferred")   # edges added by scripts/build_train_graph.py (variant C)

try:
    import torch, torch.nn as nn, torch.nn.functional as F
    from torch_geometric.nn import SAGEConv
    from torch_geometric.utils import to_undirected
except ImportError as e:
    raise SystemExit(f"PyTorch/PyG not installed ({e}). Run: pip install -r requirements-gnn.txt")
from scipy import stats
from sklearn.metrics import f1_score
from sklearn.model_selection import RepeatedStratifiedKFold

ROOT = Path(__file__).resolve().parent.parent


def tci(v):
    """mean and 95% t-interval over the given values."""
    v = np.asarray(v, float); m = float(v.mean())
    if len(v) < 2:
        return m, m, m
    h = float(stats.t.ppf(0.975, len(v) - 1) * v.std(ddof=1) / math.sqrt(len(v)))
    return m, m - h, m + h


class SageNet(nn.Module):
    """2-layer GraphSAGE; only `learned_id` nodes get a free vector (as in train_gnn.py); everything else is its connections + type."""
    def __init__(self, n, n_types, tid, id_mask, dim, out=None):
        super().__init__()
        self.emb, self.temb = nn.Embedding(n, dim), nn.Embedding(n_types, dim)
        self.c1, self.c2 = SAGEConv(dim, dim, aggr="mean"), SAGEConv(dim, dim, aggr="mean")
        self.drop = nn.Dropout(0.2)
        self.head = nn.Linear(dim, out) if out else None
        self.register_buffer("tid", tid); self.register_buffer("mask", id_mask)

    def forward(self, ei):
        h = self.emb.weight * self.mask + self.temb(self.tid)
        h = self.drop(F.relu(self.c1(h, ei)))
        return self.c2(h, ei)


# ---------------------------------------------------------------- primary: mechanism class
def mech_setup(X):
    n_dis, n_ph = X.shape
    r, c = np.nonzero(X)
    ei = to_undirected(torch.tensor(np.stack([r, n_dis + c]), dtype=torch.long), num_nodes=n_dis + n_ph)
    tid = torch.tensor([0] * n_dis + [1] * n_ph)
    mask = torch.tensor([[0.0]] * n_dis + [[1.0]] * n_ph)   # learned identity for symptom terms only
    return ei, tid, mask, n_dis, n_dis + n_ph


def mech_setup_hier(train_graph_path, ids):
    """Variant C: disease--symptom edges + inferred disease--ancestor edges + symptom is_a edges, from data/remote/train_graph.json."""
    tg = json.loads(Path(train_graph_path).read_text(encoding="utf-8"))
    dix = {d: i for i, d in enumerate(ids)}
    ph = [n["id"] for n in tg["nodes"] if n["type"] == "phenotype"]
    pix = {t: len(ids) + i for i, t in enumerate(ph)}
    pairs = []
    for e in tg["edges"]:
        if e["type"] in ("disease_has_phenotype", "disease_has_phenotype_inferred") and e["source"] in dix and e["target"] in pix:
            pairs.append((dix[e["source"]], pix[e["target"]]))
        elif e["type"] == "phenotype_is_a" and e["source"] in pix and e["target"] in pix:
            pairs.append((pix[e["source"]], pix[e["target"]]))
    n_all = len(ids) + len(ph)
    ei = to_undirected(torch.tensor(pairs, dtype=torch.long).t().contiguous(), num_nodes=n_all)
    tid = torch.tensor([0] * len(ids) + [1] * len(ph))
    mask = torch.tensor([[0.0]] * len(ids) + [[1.0]] * len(ph))
    return ei, tid, mask, len(ids), n_all


def mech_fold(setup, y_idx, n_cls, tr, te, a, seed):
    ei, tid, mask, n_dis, n_all = setup
    torch.manual_seed(seed); np.random.seed(seed)
    net = SageNet(n_all, 2, tid, mask, a.dim, out=n_cls)
    opt = torch.optim.Adam(net.parameters(), lr=0.01, weight_decay=1e-4)
    yt = torch.tensor(y_idx)
    tr_t = torch.tensor(tr)
    for _ in range(a.mech_epochs):                       # fixed epoch count, no early stopping on scored data
        net.train()
        logits = net.head(net(ei)[:n_dis])
        loss = F.cross_entropy(logits[tr_t], yt[tr_t])
        opt.zero_grad(); loss.backward(); opt.step()
    net.eval()
    with torch.no_grad():
        pred = net.head(net(ei)[:n_dis]).argmax(1).numpy()
    return pred[te]


def run_primary(a):
    ids, X, y, cnt = load(a.graph)   # labels always come from the app graph; only the model's INPUT edges differ by variant
    classes = sorted(set(y)); y_idx = np.array([classes.index(c) for c in y])
    setup = mech_setup(X) if a.variant == "A" else mech_setup_hier(a.train_graph, ids)
    rskf = RepeatedStratifiedKFold(n_splits=a.folds, n_repeats=a.repeats, random_state=0)   # identical to eval_baselines.py
    rows = []
    for f, (tr, te) in enumerate(rskf.split(X, y)):
        pred = mech_fold(setup, y_idx, len(classes), tr, te, a, seed=1000 + f)
        rows.append({"fold": f, "acc": float((pred == y_idx[te]).mean()),
                     "macro_f1": float(f1_score(y_idx[te], pred, average="macro", zero_division=0))})
        if f % 10 == 9:
            print(f"  mechanism folds done: {f + 1}", flush=True)
    res = {"acc": tci([r["acc"] for r in rows]), "macro_f1": tci([r["macro_f1"] for r in rows]), "per_fold": rows,
           "epochs": a.mech_epochs, "dim": a.dim, "classes": classes}
    # paired comparison against the baselines on identical folds
    bp = Path(a.baselines)
    if bp.exists():
        base = json.loads(bp.read_text())["per_fold"]
        res["paired_vs_baselines"] = {}
        for m, br in base.items():
            if len(br) != len(rows):
                continue
            d_acc = [r["acc"] - b["acc"] for r, b in zip(rows, br)]; d_f1 = [r["macro_f1"] - b["macro_f1"] for r, b in zip(rows, br)]
            res["paired_vs_baselines"][m] = {"acc_diff_gnn_minus_baseline": tci(d_acc), "macro_f1_diff": tci(d_f1)}
    return res


# ---------------------------------------------------------------- secondary: gene -> disease links
def link_split(graph, seed, a):
    D = prepare(graph, seed)
    n = len(D["nodes"]); types = sorted(set(D["ntype"]))
    tid = torch.tensor([types.index(t) for t in D["ntype"]])
    mask = torch.tensor([[1.0] if t in ("phenotype", "mechanism") else [0.0] for t in D["ntype"]])
    torch.manual_seed(seed); rr = random.Random(seed + 7); rn = random.Random(seed + 1)
    known = set(D["split"]["train"]) | set(D["split"]["val"]) | set(D["split"]["test"])

    def build(pairs):
        return to_undirected(torch.tensor(pairs, dtype=torch.long).t().contiguous(), num_nodes=n)

    def score(h, pairs):
        s, t = (torch.tensor(x) for x in zip(*pairs))
        return (h[s] * h[t]).sum(1)

    def neg(k):
        out = []
        while len(out) < k:
            p = (rn.choice(D["genes"]), rn.choice(D["diseases"]))
            if p not in known:
                out.append(p)
        return out

    net = SageNet(n, len(types), tid, mask, a.dim)
    opt = torch.optim.Adam(net.parameters(), lr=0.01, weight_decay=1e-4)
    pos = D["split"]["train"]
    for _ in range(a.link_epochs):
        net.train()
        sup = rr.sample(pos, max(1, int(0.3 * len(pos)))); hide = set(sup)
        h = net(build([e for e in D["mp_train"] if e not in hide]))
        ng = neg(len(sup))
        logit = torch.cat([score(h, sup), score(h, ng)]); lab = torch.cat([torch.ones(len(sup)), torch.zeros(len(ng))])
        loss = F.binary_cross_entropy_with_logits(logit, lab)
        opt.zero_grad(); loss.backward(); opt.step()
    net.eval()
    with torch.no_grad():
        h = net(build(D["mp_train"]))
        g_auc = auc(score(h, D["split"]["test"]).numpy(), score(h, D["neg"]["test"]).numpy())
    b_auc = auc(D["base"](D["split"]["test"]), D["base"](D["neg"]["test"]))
    return g_auc, b_auc, len(D["split"]["test"])


def run_secondary(a):
    if a.variant == "C":
        TG.MP_TYPES = tuple(MP_TYPES) + HIER_TYPES          # prepare() reads this module-level list at call time
    graph = json.loads(Path(a.train_graph if a.variant == "C" else a.graph).read_text(encoding="utf-8"))
    rows = []
    for s in range(1, a.splits + 1):
        g, b, nt = link_split(graph, s, a)
        rows.append({"seed": s, "gnn": round(g, 4), "baseline": round(b, 4), "n_test_links": nt})
        print(f"  split {s:2d}: GNN {g:.3f}  baseline {b:.3f}", flush=True)
    G, B = [r["gnn"] for r in rows], [r["baseline"] for r in rows]
    return {"label": "LOW-POWERED: ~11 test links per split", "gnn_auc": tci(G), "baseline_auc": tci(B),
            "paired_diff_gnn_minus_baseline": tci(np.array(G) - np.array(B)), "per_split": rows,
            "epochs": a.link_epochs, "dim": a.dim}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--graph", default=str(ROOT / "data/graph.json"))
    ap.add_argument("--baselines", default=str(ROOT / "data/remote/eval_mechanism_baselines.json"))
    ap.add_argument("--out", default=None)
    ap.add_argument("--folds", type=int, default=5); ap.add_argument("--repeats", type=int, default=10)
    ap.add_argument("--splits", type=int, default=20)
    ap.add_argument("--dim", type=int, default=64)
    ap.add_argument("--mech-epochs", type=int, default=100); ap.add_argument("--link-epochs", type=int, default=150)
    ap.add_argument("--variant", choices=["A", "C"], default="A", help="A = current (random symptom vectors, no hierarchy); C = + HPO hierarchy")
    ap.add_argument("--train-graph", default=str(ROOT / "data/remote/train_graph.json"))
    ap.add_argument("--quick", action="store_true")
    a = ap.parse_args()
    if a.out is None:
        a.out = str(ROOT / ("data/remote/eval_gnn_results.json" if a.variant == "A" else f"data/remote/eval_gnn_results_{a.variant}.json"))
    if a.quick:
        a.repeats, a.splits, a.mech_epochs, a.link_epochs = 1, 2, 30, 30
    print(f"VARIANT {a.variant}   PRIMARY: disease -> mechanism, {a.folds}-fold x {a.repeats}, {a.mech_epochs} epochs")
    prim = run_primary(a)
    print(f"  GNN (variant {a.variant})  acc {prim['acc'][0]:.3f} [{prim['acc'][1]:.3f},{prim['acc'][2]:.3f}]  macro-F1 {prim['macro_f1'][0]:.3f} [{prim['macro_f1'][1]:.3f},{prim['macro_f1'][2]:.3f}]")
    for m, d in prim.get("paired_vs_baselines", {}).items():
        x = d["acc_diff_gnn_minus_baseline"]
        print(f"    paired acc diff vs {m:42s} {x[0]:+.3f} [{x[1]:+.3f},{x[2]:+.3f}]")
    print(f"\nSECONDARY (low-powered): gene -> disease links, {a.splits} splits, {a.link_epochs} epochs")
    sec = run_secondary(a)
    print(f"  GNN AUC {sec['gnn_auc'][0]:.3f} [{sec['gnn_auc'][1]:.3f},{sec['gnn_auc'][2]:.3f}]   baseline {sec['baseline_auc'][0]:.3f} [{sec['baseline_auc'][1]:.3f},{sec['baseline_auc'][2]:.3f}]")
    d = sec["paired_diff_gnn_minus_baseline"]; print(f"  paired diff {d[0]:+.3f} [{d[1]:+.3f},{d[2]:+.3f}]")
    ref = ROOT / "data/remote/eval_gnn_results.json"
    if a.variant != "A" and ref.exists() and not a.quick:
        A = json.loads(ref.read_text())
        pa = [r["acc"] - b["acc"] for r, b in zip(prim["per_fold"], A["primary_mechanism"]["per_fold"])]
        pf = [r["macro_f1"] - b["macro_f1"] for r, b in zip(prim["per_fold"], A["primary_mechanism"]["per_fold"])]
        pl = [x["gnn"] - y["gnn"] for x, y in zip(sec["per_split"], A["secondary_gene_links"]["per_split"])]
        prim["paired_vs_variant_A"] = {"acc_diff": tci(pa), "macro_f1_diff": tci(pf)}
        sec["paired_vs_variant_A"] = {"auc_diff": tci(pl)}
        print(f"\nVariant {a.variant} minus variant A (paired): mechanism acc {tci(pa)[0]:+.3f} [{tci(pa)[1]:+.3f},{tci(pa)[2]:+.3f}]   link AUC {tci(pl)[0]:+.3f} [{tci(pl)[1]:+.3f},{tci(pl)[2]:+.3f}]")
    Path(a.out).write_text(json.dumps({"primary_mechanism": prim, "secondary_gene_links": sec, "settings": vars(a)}, indent=1))
    print("wrote", a.out)


if __name__ == "__main__":
    main()