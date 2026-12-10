#!/usr/bin/env python3
"""Steps 1-3: score GraphSAGE variants on the SAME folds as scripts/eval_baselines.py.

Variants (one change at a time):
            symptom-term features        symptom hierarchy (HPO is_a)
   A        random learned vectors       no     <- the project's current model
   B        text embeddings              no
   C        random learned vectors       yes
   D        text embeddings              yes
Text variants need a cache from scripts/embed_text.py (--encoder minilm|sapbert). ONLY symptom terms get text vectors; diseases and genes
stay featureless, because disease names/aliases reveal the mechanism and the gene (a leak for both tasks).

PRIMARY   disease -> mechanism class. Same labels and RepeatedStratifiedKFold(seed 0) as eval_baselines.py (fold i here == fold i there).
          Graph input = disease--symptom edges (+ hierarchy edges for C/D). No gene/mechanism/cluster edges, so the label cannot be read off the graph.
          Test diseases stay in the graph (transductive) but their labels are never used. Epochs fixed up front, no best-epoch picking.
SECONDARY gene -> disease links over N random splits (default 20), mean and 95% interval, LOW-POWERED (~11 test links each).
Hyper-parameters (dim 64, lr 0.01, wd 1e-4, dropout 0.2, 100/150 epochs) were fixed before scoring and never tuned on a scored fold.
Run: python scripts/eval_gnn.py [--variant A|B|C|D] [--encoder minilm|sapbert] [--quick]   -> data/remote/eval_gnn_results*.json
"""
import argparse, collections, glob, json, math, random, sys, warnings
from pathlib import Path

import numpy as np

warnings.filterwarnings("ignore", category=FutureWarning)
sys.path.insert(0, str(Path(__file__).resolve().parent))
from eval_baselines import load            # labels, symptom matrix, class pooling
import train_gnn as TG                     # numpy-only helpers (torch is imported lazily inside train_gnn.main)
from train_gnn import prepare, auc, MP_TYPES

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
HIER_TYPES = ("phenotype_is_a", "disease_has_phenotype_inferred")     # added by scripts/build_train_graph.py
VARIANTS = {"A": (False, False), "B": (True, False), "C": (False, True), "D": (True, True)}   # (text features, hierarchy)


def tci(v):
    """mean and 95% t-interval over the given values."""
    v = np.asarray(v, float); m = float(v.mean())
    if len(v) < 2:
        return m, m, m
    h = float(stats.t.ppf(0.975, len(v) - 1) * v.std(ddof=1) / math.sqrt(len(v)))
    return m, m - h, m + h


def load_text(encoder, mode):
    hits = sorted(glob.glob(str(ROOT / f"data/cache/text_{encoder}_{mode}_*.npz")), key=lambda p: Path(p).stat().st_mtime)
    if not hits:
        raise SystemExit(f"no text embeddings for encoder '{encoder}' ({mode}). Run: python scripts/embed_text.py --encoder {encoder}")
    z = np.load(hits[-1])
    print(f"text embeddings: {Path(hits[-1]).name}  ({len(z['ids'])} x {z['vecs'].shape[1]})")
    return {i: v for i, v in zip(z["ids"].tolist(), z["vecs"])}, Path(hits[-1]).name


class SageNet(nn.Module):
    """2-layer GraphSAGE. Per node: learned vector where id_mask=1, projected text vector where txt_mask=1, plus a node-type vector.
    Diseases/genes get neither: they are represented only by what they connect to."""
    def __init__(self, n, n_types, tid, id_mask, dim, out=None, feat=None, txt_mask=None, p_drop=0.2):
        super().__init__()
        self.emb, self.temb = nn.Embedding(n, dim), nn.Embedding(n_types, dim)
        self.c1, self.c2 = SAGEConv(dim, dim, aggr="mean"), SAGEConv(dim, dim, aggr="mean")
        self.drop = nn.Dropout(p_drop)
        self.head = nn.Linear(dim, out) if out else None
        self.proj = nn.Linear(feat.shape[1], dim) if feat is not None else None
        self.register_buffer("tid", tid); self.register_buffer("mask", id_mask)
        if feat is not None:
            self.register_buffer("feat", feat); self.register_buffer("tmask", txt_mask)

    def forward(self, ei):
        h = self.emb.weight * self.mask + self.temb(self.tid)
        if self.proj is not None:
            h = h + self.proj(self.feat) * self.tmask
        h = self.drop(F.relu(self.c1(h, ei)))
        return self.c2(h, ei)


def text_matrix(ids_by_row, text):
    d = len(next(iter(text.values())))
    M = np.zeros((len(ids_by_row), d), np.float32); has = np.zeros((len(ids_by_row), 1), np.float32)
    for i, t in enumerate(ids_by_row):
        if t is not None:
            M[i] = text[t]; has[i] = 1.0       # KeyError here = a symptom term has no embedding: fail loudly
    return torch.tensor(M), torch.tensor(has)


# ---------------------------------------------------------------- primary: mechanism class
def symptom_terms(graph_path, ids):
    """same column order as eval_baselines.load(): sorted set of symptom terms annotated to any disease."""
    g = json.loads(Path(graph_path).read_text(encoding="utf-8"))
    ph = collections.defaultdict(set)
    for e in g["edges"]:
        if e["type"] == "disease_has_phenotype":
            ph[e["source"]].add(e["target"])
    return sorted({p for d in ids for p in ph[d]})


def mech_graph(ids, X, a, text):
    use_text, hier = VARIANTS[a.variant]
    n_dis = len(ids)
    if hier:
        tg = json.loads(Path(a.train_graph).read_text(encoding="utf-8"))
        dix = {d: i for i, d in enumerate(ids)}
        ph = [n["id"] for n in tg["nodes"] if n["type"] == "phenotype"]
        pix = {t: n_dis + i for i, t in enumerate(ph)}
        pairs = []
        for e in tg["edges"]:
            if e["type"] in ("disease_has_phenotype", "disease_has_phenotype_inferred") and e["source"] in dix and e["target"] in pix:
                pairs.append((dix[e["source"]], pix[e["target"]]))
            elif e["type"] == "phenotype_is_a" and e["source"] in pix and e["target"] in pix:
                pairs.append((pix[e["source"]], pix[e["target"]]))
    else:
        ph = symptom_terms(a.graph, ids)
        assert len(ph) == X.shape[1]
        r, c = np.nonzero(X)
        pairs = [(int(i), n_dis + int(j)) for i, j in zip(r, c)]
    n_all = n_dis + len(ph)
    ei = to_undirected(torch.tensor(pairs, dtype=torch.long).t().contiguous(), num_nodes=n_all)
    tid = torch.tensor([0] * n_dis + [1] * len(ph))
    if use_text:
        feat, has = text_matrix([None] * n_dis + ph, text)
        return ei, tid, torch.zeros(n_all, 1), n_dis, n_all, feat, has
    return ei, tid, torch.tensor([[0.0]] * n_dis + [[1.0]] * len(ph)), n_dis, n_all, None, None


def mech_fold(G, y_idx, n_cls, tr, te, a, seed):
    ei, tid, mask, n_dis, n_all, feat, has = G
    torch.manual_seed(seed); np.random.seed(seed)
    net = SageNet(n_all, 2, tid, mask, a.dim, out=n_cls, feat=feat, txt_mask=has)
    opt = torch.optim.Adam(net.parameters(), lr=0.01, weight_decay=1e-4)
    yt, tr_t = torch.tensor(y_idx), torch.tensor(tr)
    for _ in range(a.mech_epochs):                       # fixed epoch count, no early stopping on scored data
        net.train()
        loss = F.cross_entropy(net.head(net(ei)[:n_dis])[tr_t], yt[tr_t])
        opt.zero_grad(); loss.backward(); opt.step()
    net.eval()
    with torch.no_grad():
        pred = net.head(net(ei)[:n_dis]).argmax(1).numpy()
    return pred[te]


def run_primary(a, text):
    ids, X, y, cnt = load(a.graph)   # labels always come from the app graph; only the model's INPUT edges/features differ by variant
    classes = sorted(set(y)); y_idx = np.array([classes.index(c) for c in y])
    G = mech_graph(ids, X, a, text)
    rskf = RepeatedStratifiedKFold(n_splits=a.folds, n_repeats=a.repeats, random_state=0)   # identical to eval_baselines.py
    rows = []
    for f, (tr, te) in enumerate(rskf.split(X, y)):
        pred = mech_fold(G, y_idx, len(classes), tr, te, a, seed=1000 + f)
        rows.append({"fold": f, "acc": float((pred == y_idx[te]).mean()), "macro_f1": float(f1_score(y_idx[te], pred, average="macro", zero_division=0))})
        if f % 10 == 9:
            print(f"  mechanism folds done: {f + 1}", flush=True)
    res = {"acc": tci([r["acc"] for r in rows]), "macro_f1": tci([r["macro_f1"] for r in rows]), "per_fold": rows,
           "epochs": a.mech_epochs, "dim": a.dim, "classes": classes}
    bp = Path(a.baselines)
    if bp.exists():
        res["paired_vs_baselines"] = {}
        for m, br in json.loads(bp.read_text())["per_fold"].items():
            if len(br) == len(rows):
                res["paired_vs_baselines"][m] = {"acc_diff_gnn_minus_baseline": tci([r["acc"] - b["acc"] for r, b in zip(rows, br)]),
                                                 "macro_f1_diff": tci([r["macro_f1"] - b["macro_f1"] for r, b in zip(rows, br)])}
    return res


# ---------------------------------------------------------------- secondary: gene -> disease links
def link_split(graph, seed, a, text):
    use_text, hier = VARIANTS[a.variant]
    D = prepare(graph, seed)
    n = len(D["nodes"]); types = sorted(set(D["ntype"]))
    tid = torch.tensor([types.index(t) for t in D["ntype"]])
    learned = ("mechanism",) if use_text else ("phenotype", "mechanism")
    mask = torch.tensor([[1.0] if t in learned else [0.0] for t in D["ntype"]])
    feat = has = None
    if use_text:
        feat, has = text_matrix([nd["id"] if nd["type"] == "phenotype" else None for nd in D["nodes"]], text)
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

    net = SageNet(n, len(types), tid, mask, a.dim, feat=feat, txt_mask=has)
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
    return g_auc, auc(D["base"](D["split"]["test"]), D["base"](D["neg"]["test"])), len(D["split"]["test"])


def run_secondary(a, text):
    _, hier = VARIANTS[a.variant]
    if hier:
        TG.MP_TYPES = tuple(MP_TYPES) + HIER_TYPES          # prepare() reads this module-level list at call time
    graph = json.loads(Path(a.train_graph if hier else a.graph).read_text(encoding="utf-8"))
    rows = []
    for s in range(1, a.splits + 1):
        g, b, nt = link_split(graph, s, a, text)
        rows.append({"seed": s, "gnn": round(g, 4), "baseline": round(b, 4), "n_test_links": nt})
        print(f"  split {s:2d}: GNN {g:.3f}  baseline {b:.3f}", flush=True)
    G, B = [r["gnn"] for r in rows], [r["baseline"] for r in rows]
    return {"label": "LOW-POWERED: ~11 test links per split", "gnn_auc": tci(G), "baseline_auc": tci(B),
            "paired_diff_gnn_minus_baseline": tci(np.array(G) - np.array(B)), "per_split": rows, "epochs": a.link_epochs, "dim": a.dim}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--graph", default=str(ROOT / "data/graph.json"))
    ap.add_argument("--train-graph", default=str(ROOT / "data/remote/train_graph.json"))
    ap.add_argument("--baselines", default=str(ROOT / "data/remote/eval_mechanism_baselines.json"))
    ap.add_argument("--out", default=None)
    ap.add_argument("--variant", choices=list(VARIANTS), default="A")
    ap.add_argument("--encoder", default="minilm", help="text encoder for variants B/D (cache from scripts/embed_text.py)")
    ap.add_argument("--text", default="full", choices=["full", "names"])
    ap.add_argument("--folds", type=int, default=5); ap.add_argument("--repeats", type=int, default=10)
    ap.add_argument("--splits", type=int, default=20)
    ap.add_argument("--dim", type=int, default=64)
    ap.add_argument("--mech-epochs", type=int, default=100); ap.add_argument("--link-epochs", type=int, default=150)
    ap.add_argument("--quick", action="store_true", help="tiny smoke test; writes nothing unless --out is given")
    a = ap.parse_args()
    use_text, _ = VARIANTS[a.variant]
    if a.quick:
        a.repeats, a.splits, a.mech_epochs, a.link_epochs = 1, 2, 30, 30
    tag = a.variant if not use_text else f"{a.variant}_{a.encoder}_{a.text}"
    if a.out is None and not a.quick:
        a.out = str(ROOT / ("data/remote/eval_gnn_results.json" if a.variant == "A" else f"data/remote/eval_gnn_results_{tag}.json"))
    text, text_file = load_text(a.encoder, a.text) if use_text else (None, None)
    print(f"VARIANT {a.variant}{' (' + a.encoder + ', ' + a.text + ')' if use_text else ''}   PRIMARY: disease -> mechanism, {a.folds}-fold x {a.repeats}, {a.mech_epochs} epochs")
    prim = run_primary(a, text)
    print(f"  GNN (variant {tag})  acc {prim['acc'][0]:.3f} [{prim['acc'][1]:.3f},{prim['acc'][2]:.3f}]  macro-F1 {prim['macro_f1'][0]:.3f} [{prim['macro_f1'][1]:.3f},{prim['macro_f1'][2]:.3f}]")
    for m, d in prim.get("paired_vs_baselines", {}).items():
        x = d["acc_diff_gnn_minus_baseline"]
        print(f"    paired acc diff vs {m:42s} {x[0]:+.3f} [{x[1]:+.3f},{x[2]:+.3f}]")
    print(f"\nSECONDARY (low-powered): gene -> disease links, {a.splits} splits, {a.link_epochs} epochs")
    sec = run_secondary(a, text)
    print(f"  GNN AUC {sec['gnn_auc'][0]:.3f} [{sec['gnn_auc'][1]:.3f},{sec['gnn_auc'][2]:.3f}]   baseline {sec['baseline_auc'][0]:.3f} [{sec['baseline_auc'][1]:.3f},{sec['baseline_auc'][2]:.3f}]")
    d = sec["paired_diff_gnn_minus_baseline"]; print(f"  paired diff {d[0]:+.3f} [{d[1]:+.3f},{d[2]:+.3f}]")
    ref = ROOT / "data/remote/eval_gnn_results.json"
    if a.variant != "A" and ref.exists() and not a.quick:
        A = json.loads(ref.read_text())
        pa = [r["acc"] - b["acc"] for r, b in zip(prim["per_fold"], A["primary_mechanism"]["per_fold"])]
        pf = [r["macro_f1"] - b["macro_f1"] for r, b in zip(prim["per_fold"], A["primary_mechanism"]["per_fold"])]
        pl = [x["gnn"] - y["gnn"] for x, y in zip(sec["per_split"], A["secondary_gene_links"]["per_split"])]
        prim["paired_vs_variant_A"] = {"acc_diff": tci(pa), "macro_f1_diff": tci(pf)}; sec["paired_vs_variant_A"] = {"auc_diff": tci(pl)}
        print(f"\nVariant {tag} minus variant A (paired): mechanism acc {tci(pa)[0]:+.3f} [{tci(pa)[1]:+.3f},{tci(pa)[2]:+.3f}]   link AUC {tci(pl)[0]:+.3f} [{tci(pl)[1]:+.3f},{tci(pl)[2]:+.3f}]")
    if a.out:
        Path(a.out).write_text(json.dumps({"variant": tag, "text_cache": text_file, "primary_mechanism": prim, "secondary_gene_links": sec, "settings": vars(a)}, indent=1))
        print("wrote", a.out)


if __name__ == "__main__":
    main()