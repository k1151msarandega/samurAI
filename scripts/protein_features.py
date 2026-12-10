"""Protein-level binary features per disease from data/cache/uniprot_genes.json (see fetch_uniprot.py).

Groups: transmembrane / signal-peptide / length / EC class, subcellular-location terms, InterPro domains.
A disease with several genes gets the union of its genes' features.
"""
import json
import re

import numpy as np

try:
    from features import ROOT, matrix
except ImportError:
    from scripts.features import ROOT, matrix

CACHE = ROOT / "data/cache/uniprot_genes.json"


def gene_feature_sets(entry):
    f = set()
    ntm = len(re.findall(r"TRANSMEM", entry.get("Transmembrane", "")))
    f.add("tm:0" if ntm == 0 else "tm:1" if ntm == 1 else "tm:2-5" if ntm <= 5 else "tm:6+")
    f.add("signal" if entry.get("Signal peptide") else "nosignal")
    L = int(entry.get("Length") or 0)
    f.add("len:" + ("<300" if L < 300 else "<600" if L < 600 else "<1000" if L < 1000 else ">=1000"))
    for ec in filter(None, re.split(r"[;\s]+", entry.get("EC number", ""))):
        f.add("ec:" + ec.split(".")[0])
    loc = entry.get("Subcellular location [CC]", "")
    loc = re.sub(r"\{[^}]*\}", "", loc.replace("SUBCELLULAR LOCATION:", ""))  # drop evidence tags
    for part in re.split(r"[.;]", loc):
        part = re.sub(r"\[.*?\]:", "", part).strip().lower()
        if part and not part.startswith("note"):
            f.add("loc:" + part)
    for d in filter(None, entry.get("InterPro", "").split(";")):
        f.add("ipr:" + d)
    return f


def protein_matrix(dis, cache=CACHE):
    data = json.loads(cache.read_text(encoding="utf-8"))
    sets = []
    for d in dis:
        s = set()
        for g in d["genes"]:
            if data.get(g):
                s |= gene_feature_sets(data[g])
        sets.append(s)
    return matrix(sets)  # (X, term names)
