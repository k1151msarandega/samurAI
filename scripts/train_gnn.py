#!/usr/bin/env python3
"""Train a GraphSAGE link predictor with PyTorch Geometric (https://pyg.org) on the atlas graph.

Task    : predict missing gene->disease links. Held-out edges are removed from message passing, so the score is honest.
Compare : the GNN's held-out ROC-AUC is reported next to a phenotype-similarity baseline (no learning).
Output  : data/remote/gnn_predictions.json -> build_graph.py adds `gnn_predicted` edges (evidence_type "predicted")
          and records the held-out AUCs in meta.gnn so the UI can show them.

Install : pip install -r requirements-gnn.txt     (torch + torch_geometric; both plain pip wheels)
Run     : python scripts/train_gnn.py [--epochs 200] [--dim 64] [--topk 5]
"""
import argparse, collections, json, math, random
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
MP_TYPES = ("gene_causes_disease", "disease_has_phenotype", "gene_in_pathway", "gene_in_mechanism", "gene_variants_in_disease",
            "group_focuses_on_gene", "trial_studies_disease", "paper_about_disease", "grant_funds_disease")


def auc(pos, neg):
    """ROC-AUC via ranks with ties handled (Mann-Whitney U)."""
    s = np.concatenate([pos, neg]); order = s.argsort(kind="mergesort"); ranks = np.empty(len(s)); i = 0
    ss = s[order]
    while i < len(ss):
        j = i
        while j + 1 < len(ss) and ss[j + 1] == ss[i]:
            j += 1
        ranks[order[i:j + 1]] = (i + j) / 2 + 1; i = j + 1
    return float((ranks[:len(pos)].sum() - len(pos) * (len(pos) + 1) / 2) / (len(pos) * len(neg)))


def prepare(graph, seed=42, val=0.1, test=0.1):
    """Pure-numpy preparation (testable without torch): indices, message-passing edges, splits, similarity baseline."""
    rnd = random.Random(seed)
    nodes = graph["nodes"]; idx = {n["id"]: i for i, n in enumerate(nodes)}
    ntype = [n["type"] for n in nodes]
    edges = [(idx[e["source"]], idx[e["target"]], e["type"]) for e in graph["edges"] if e["type"] in MP_TYPES and e["source"] in idx and e["target"] in idx]
    gd = [(s, t) for s, t, k in edges if k == "gene_causes_disease"]
    rnd.shuffle(gd)
    nv, nt = max(1, int(len(gd) * val)), max(1, int(len(gd) * test))
    split = {"val": gd[:nv], "test": gd[nv:nv + nt], "train": gd[nv + nt:]}
    held = set(split["val"]) | set(split["test"])
    mp_train = [(s, t) for s, t, k in edges if not (k == "gene_causes_disease" and (s, t) in held)]
    genes = [i for i, t in enumerate(ntype) if t == "gene"]; diseases = [i for i, t in enumerate(ntype) if t == "disease"]
    known = set(gd)

    def negatives(n):
        out = set()
        while len(out) < n:
            p = (rnd.choice(genes), rnd.choice(diseases))
            if p not in known:
                out.add(p)
        return list(out)

    neg = {k: negatives(len(v)) for k, v in split.items()}
    # phenotype baseline: score(g,d) = max similarity between d and the diseases g is known (train) to cause
    ph = collections.defaultdict(set)
    for s, t, k in edges:
        if k == "disease_has_phenotype":
            ph[s].add(t)
    df = collections.Counter(p for v in ph.values() for p in v); N = max(1, len(ph))
    ic = {p: -math.log(c / N) + 1e-9 for p, c in df.items()}

    def sim(a, b):
        u = ph[a] | ph[b]
        return sum(ic[p] for p in ph[a] & ph[b]) / (sum(ic[p] for p in u) or 1)

    g_train = collections.defaultdict(set)
    for g, d in split["train"]:
        g_train[g].add(d)

    def base(pairs):
        return np.array([max([sim(d, d2) for d2 in g_train[g]] or [0.0]) for g, d in pairs])

    return {"nodes": nodes, "idx": idx, "ntype": ntype, "mp_train": mp_train, "mp_all": [(s, t) for s, t, _ in edges],
            "split": split, "neg": neg, "base": base, "genes": genes, "diseases": diseases, "ph": ph, "sim": sim}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--graph", default=str(ROOT / "data/graph.json"))
    ap.add_argument("--out", default=str(ROOT / "data/remote/gnn_predictions.json"))
    ap.add_argument("--epochs", type=int, default=200)
    ap.add_argument("--dim", type=int, default=64)
    ap.add_argument("--topk", type=int, default=3)
    ap.add_argument("--min-score", type=float, default=0.97)
    ap.add_argument("--seed", type=int, default=42)
    a = ap.parse_args()
    try:
        import torch, torch.nn as nn, torch.nn.functional as F
        from torch_geometric.nn import SAGEConv
        from torch_geometric.utils import to_undirected
    except ImportError as e:
        raise SystemExit(f"PyTorch/PyG not installed ({e}). Run: pip install -r requirements-gnn.txt")

    torch.manual_seed(a.seed); np.random.seed(a.seed)
    g = json.loads(Path(a.graph).read_text(encoding="utf-8"))
    D = prepare(g, a.seed)
    n = len(D["nodes"])
    types = sorted(set(D["ntype"])); tid = torch.tensor([types.index(t) for t in D["ntype"]])
    # Only phenotype/mechanism nodes get a learned identity (they are shared by many diseases/genes, so it generalises).
    # Genes and diseases are represented ONLY by what they connect to; a free per-gene/disease vector just memorises the training links.
    idmask = torch.tensor([[1.0] if t in ("phenotype", "mechanism") else [0.0] for t in D["ntype"]])

    class Net(nn.Module):
        def __init__(self, dim):
            super().__init__()
            self.emb = nn.Embedding(n, dim)               # learned node identity
            self.temb = nn.Embedding(len(types), dim)     # node type
            self.c1, self.c2 = SAGEConv(dim, dim, aggr="mean"), SAGEConv(dim, dim, aggr="mean")
            self.drop = nn.Dropout(0.2)

        def forward(self, graph):
            h = self.emb.weight * idmask + self.temb(tid)
            h = F.relu(self.c1(h, graph)); h = self.drop(h)
            return self.c2(h, graph)

    def build(pairs):
        ei = torch.tensor(pairs, dtype=torch.long).t().contiguous()
        return to_undirected(ei, num_nodes=n)   # message passing runs both ways; SAGEConv keeps each node's own features

    def score(h, pairs):
        s, t = (torch.tensor(x) for x in zip(*pairs))
        return (h[s] * h[t]).sum(1)

    def fit(mp_edges, pos, neg_pool_fn, epochs, eval_fn=None, eval_graph=None):
        """Each epoch a random 30% of the training links are REMOVED from message passing and used as the targets,
        so the model must infer a link from the surrounding graph (as it must for a truly unseen link), never read it off adjacency.
        With eval_fn (returns validation AUC) the weights from the best validation epoch are kept."""
        net = Net(a.dim); opt = torch.optim.Adam(net.parameters(), lr=0.01, weight_decay=1e-4)
        best = (-1.0, 0, None); rr = random.Random(a.seed + 7)
        for ep in range(1, epochs + 1):
            net.train()
            sup = rr.sample(pos, max(1, int(0.3 * len(pos)))); hide = set(sup)
            graph = build([e for e in mp_edges if e not in hide])
            h = net(graph)
            neg = neg_pool_fn(len(sup))
            logit = torch.cat([score(h, sup), score(h, neg)]); y = torch.cat([torch.ones(len(sup)), torch.zeros(len(neg))])
            loss = F.binary_cross_entropy_with_logits(logit, y)
            opt.zero_grad(); loss.backward(); opt.step()
            if eval_fn and ep % 5 == 0:
                v = eval_fn(net, eval_graph)
                if v > best[0]:
                    best = (v, ep, {k: x.clone() for k, x in net.state_dict().items()})
                if ep % 20 == 0:
                    print(f"epoch {ep:4d}  loss {loss.item():.4f}  val AUC {v}  (best {best[0]} @ {best[1]})")
        if best[2] is not None:
            net.load_state_dict(best[2])
        fit.best_epoch = best[1] or epochs
        return net

    known = set(D["split"]["train"]) | set(D["split"]["val"]) | set(D["split"]["test"])
    rnd = random.Random(a.seed + 1)

    def sample_neg(k):
        out = []
        while len(out) < k:
            p = (rnd.choice(D["genes"]), rnd.choice(D["diseases"]))
            if p not in known:
                out.append(p)
        return out

    def heldout_auc(net, graph, which="val"):
        net.eval()
        with torch.no_grad():
            h = net(graph)
            return round(auc(score(h, D["split"][which]).numpy(), score(h, D["neg"][which]).numpy()), 4)

    tg = build(D["mp_train"])
    net = fit(D["mp_train"], D["split"]["train"], sample_neg, a.epochs, lambda m, gr: heldout_auc(m, gr, "val"), tg)
    best_ep = fit.best_epoch
    test_auc = heldout_auc(net, tg, "test")
    base_auc = round(auc(D["base"](D["split"]["test"]), D["base"](D["neg"]["test"])), 4)
    print(f"\nHELD-OUT TEST  GNN AUC {test_auc}   phenotype-similarity baseline AUC {base_auc}")

    # final model on every edge -> disease embeddings -> predicted disease-disease relatedness
    full = build(D["mp_all"])
    allpos = [p for v in D["split"].values() for p in v]
    net = fit(D["mp_all"], allpos, sample_neg, max(20, best_ep))
    net.eval()
    with torch.no_grad():
        h = net(full).numpy()
    dis = D["diseases"]; E = h[dis]
    E = E - E.mean(0, keepdims=True)                      # drop the component every disease shares, or all cosines collapse to ~1
    E = E / (np.linalg.norm(E, axis=1, keepdims=True) + 1e-9); S = E @ E.T
    nodes = D["nodes"]
    # score = percentile rank among all disease pairs ("more similar than X% of pairs"); raw cosine saturates near 1 and is not a confidence
    iu = np.triu_indices(len(dis), 1); allv = np.sort(S[iu]); rank = np.searchsorted(allv, S) / len(allv)
    linked = {(e["source"], e["target"]) for e in g["edges"] if e["type"] == "similar_to"}
    preds, seen = [], set()
    for i, di in enumerate(dis):
        order = np.argsort(-S[i])
        k = 0
        for j in order:
            if j == i:
                continue
            sc = float(rank[i, j])
            if sc < a.min_score or k >= a.topk:
                break
            s_id, t_id = nodes[di]["id"], nodes[dis[j]]["id"]
            key = tuple(sorted((s_id, t_id)))
            k += 1
            if key in seen:
                continue
            seen.add(key)
            preds.append({"source": key[0], "target": key[1], "score": round(sc, 3),
                          "novel": (s_id, t_id) not in linked and (t_id, s_id) not in linked})
    out = {"model": {"name": "GraphSAGE (PyTorch Geometric)", "layers": 2, "dim": a.dim, "epochs": a.epochs, "best_epoch": best_ep, "seed": a.seed,
                     "method": "2-layer GraphSAGE, trained to predict held-out gene->disease links; disease embeddings ranked by cosine similarity",
                     "test_auc": test_auc, "baseline_auc": base_auc, "baseline": "max IC-weighted phenotype similarity to diseases the gene is known to cause",
                     "n_nodes": n, "n_train_edges": len(D["mp_train"]), "n_predictions": len(preds), "n_novel": sum(p["novel"] for p in preds)},
           "predictions": preds}
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    Path(a.out).write_text(json.dumps(out, indent=1), encoding="utf-8")
    print(f"wrote {a.out}: {len(preds)} predictions ({out['model']['n_novel']} novel). Next: python scripts/build_graph.py")


if __name__ == "__main__":
    main()
