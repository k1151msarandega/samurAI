"""Gene-level features (Reactome pathways, GO terms) and gene-grouped cross-validation for the mechanism task.

Why grouped: 28 of the 49 genes cause more than one of the 107 diseases. In ordinary k-fold a disease's gene-mates sit in
the training set, which inflates accuracy (symptoms-only 5-NN: 66.5% random folds vs ~49% when whole genes are held out).
Gene features also leak the label under random folds, because the curated mechanism is assigned per gene.

Needs data/raw/{genes_to_phenotype.txt, NCBI2Reactome_All_Levels.txt, goa_human.gaf.gz} (see scripts/fetch_raw.py).
"""
import collections
import csv
import gzip
from pathlib import Path

import numpy as np
from sklearn.model_selection import StratifiedGroupKFold

try:
    from features import ROOT, curated, matrix
except ImportError:  # imported as scripts.gene_features
    from scripts.features import ROOT, curated, matrix

RAW = ROOT / "data/raw"


def gene_sets(dis):
    """Per disease: Reactome pathway ids (all levels, human) and GO term ids of its gene(s)."""
    sym2ncbi = {r["gene_symbol"]: r["ncbi_gene_id"]
                for r in csv.DictReader(open(RAW / "genes_to_phenotype.txt", encoding="utf-8"), delimiter="\t")}
    reac = collections.defaultdict(set)
    for ln in open(RAW / "NCBI2Reactome_All_Levels.txt", encoding="utf-8"):
        p = ln.rstrip("\n").split("\t")
        if len(p) >= 6 and p[5] == "Homo sapiens":
            reac[p[0]].add(p[1])
    go = collections.defaultdict(set)
    for ln in gzip.open(RAW / "goa_human.gaf.gz", "rt"):
        if ln[0] != "!":
            p = ln.split("\t")
            go[p[2]].add(p[4])
    genes = [d["genes"] for d in dis]
    union = lambda src, key: [set().union(*[src.get(key(g), set()) for g in gs]) if gs else set() for gs in genes]
    return union(reac, lambda g: sym2ncbi.get(g, "")), union(go, lambda g: g), genes


def gene_groups(genes):
    """Group id per disease = its first gene symbol (diseases of one gene stay in one fold)."""
    return np.array([sorted(gs)[0] if gs else f"none{i}" for i, gs in enumerate(genes)])


def grouped_splits(y, groups, rep, folds=5):
    return list(StratifiedGroupKFold(folds, shuffle=True, random_state=rep).split(np.zeros(len(y)), y, groups))


def build(graph_path=ROOT / "data/graph.json"):
    """Everything an experiment needs: ids, y, dis, matrices (Xfull, Xr, Xg), groups."""
    from features import curated_full
    ids, _, y, dis = curated(graph_path)
    _, Xfull, _, _ = curated_full(graph_path)
    rs, gs, genes = gene_sets(dis)
    Xr, _ = matrix(rs)
    Xg, _ = matrix(gs)
    return dict(ids=ids, y=y, dis=dis, Xfull=Xfull, Xr=Xr, Xg=Xg, groups=gene_groups(genes))
