#!/usr/bin/env python3
"""Step 2: build the TRAINING graph = data/graph.json + the HPO symptom hierarchy. data/graph.json itself is never modified (the app reads it).

Adds, from the pinned HPO release (hp.obo):
  * phenotype_is_a                  child term -> parent term ("is a kind of") for every term on a path from an annotated symptom to the root
  * disease_has_phenotype_inferred  disease -> each ANCESTOR of its annotated symptoms (annotations passed up the tree)
  * the ancestor terms themselves as phenotype nodes (flagged added_for_training)
Drops model outputs so training never consumes predictions: gnn_predicted and similar_to edges are left out.
Excludes the two uninformative roots (HP:0000001 "All", HP:0000118 "Phenotypic abnormality"), which every disease would share.
Also writes data/remote/hpo_terms.json (name, synonyms, definition, parents per term) as the text source for Step 3.

Source: Human Phenotype Ontology release v2026-09-01, https://github.com/obophenotype/human-phenotype-ontology/releases/download/v2026-09-01/hp.obo
Run   : python scripts/build_train_graph.py            (downloads hp.obo once into data/raw/ if missing; data/raw is not committed)
"""
import argparse, collections, json, re, urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HPO_TAG = "v2026-09-01"
HPO_URL = f"https://github.com/obophenotype/human-phenotype-ontology/releases/download/{HPO_TAG}/hp.obo"
ROOTS = {"HP:0000001", "HP:0000118"}
DROP_EDGE_TYPES = {"gnn_predicted", "similar_to"}


def parse_obo(path):
    terms, cur = {}, None
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        if line == "[Term]":
            cur = {"id": None, "name": "", "def": "", "synonyms": [], "parents": [], "alt": [], "obsolete": False}
            continue
        if line.startswith("[") and line != "[Term]":
            cur = None
            continue
        if cur is None or ": " not in line:
            continue
        k, v = line.split(": ", 1)
        if k == "id":
            cur["id"] = v; terms[v] = cur
        elif k == "name":
            cur["name"] = v
        elif k == "def":
            m = re.match(r'"(.*?)(?<!\\)"', v); cur["def"] = m.group(1) if m else ""
        elif k == "synonym":
            m = re.match(r'"(.*?)(?<!\\)"\s+(\w+)', v)
            if m and m.group(2) in ("EXACT", "RELATED", "BROAD", "NARROW"):
                cur["synonyms"].append(m.group(1))
        elif k == "is_a":
            cur["parents"].append(v.split(" ! ")[0].strip())
        elif k == "alt_id":
            cur["alt"].append(v)
        elif k == "is_obsolete" and v == "true":
            cur["obsolete"] = True
    alt = {a: t["id"] for t in terms.values() for a in t["alt"]}
    return terms, alt


def ancestors(tid, terms, memo):
    if tid in memo:
        return memo[tid]
    out = set()
    for p in terms[tid]["parents"] if tid in terms else []:
        if p in terms:
            out.add(p); out |= ancestors(p, terms, memo)
    memo[tid] = out
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--graph", default=str(ROOT / "data/graph.json"))
    ap.add_argument("--obo", default=str(ROOT / f"data/raw/hp-{HPO_TAG}.obo"))
    ap.add_argument("--out", default=str(ROOT / "data/remote/train_graph.json"))
    ap.add_argument("--terms-out", default=str(ROOT / "data/remote/hpo_terms.json"))
    a = ap.parse_args()
    obo = Path(a.obo)
    if not obo.exists():
        obo.parent.mkdir(parents=True, exist_ok=True)
        print("downloading", HPO_URL); urllib.request.urlretrieve(HPO_URL, obo)
    terms, alt = parse_obo(obo)
    g = json.loads(Path(a.graph).read_text(encoding="utf-8"))
    ph_nodes = {n["id"]: n for n in g["nodes"] if n["type"] == "phenotype"}
    canon = {t: (t if t in terms else alt.get(t)) for t in ph_nodes}
    missing = [t for t, c in canon.items() if c is None]
    renamed = {t: c for t, c in canon.items() if c and c != t}
    obsolete = [t for t, c in canon.items() if c and terms[c]["obsolete"]]
    memo = {}
    anc_of = {t: (ancestors(c, terms, memo) - ROOTS) if c else set() for t, c in canon.items()}
    all_anc = set().union(*anc_of.values()) if anc_of else set()
    new_terms = sorted(all_anc - set(ph_nodes))
    nodes = list(g["nodes"])
    for t in new_terms:
        nodes.append({"id": t, "type": "phenotype", "label": terms[t]["name"], "aliases": [], "ic": None,
                      "added_for_training": True, "source": f"HPO {HPO_TAG}"})
    keep_terms = set(ph_nodes) | set(new_terms)
    edges = [e for e in g["edges"] if e["type"] not in DROP_EDGE_TYPES]
    n_is_a = n_inf = 0
    seen_isa = set()
    for t in sorted(keep_terms):
        c = canon.get(t, t)
        if not c:
            continue
        for p in terms[c]["parents"]:
            if p in ROOTS or p not in keep_terms or (t, p) in seen_isa:
                continue
            seen_isa.add((t, p)); n_is_a += 1
            edges.append({"id": f"phenotype_is_a:{t}->{p}", "type": "phenotype_is_a", "source": t, "target": p, "evidence_type": "curated",
                          "evidence": [{"source": f"HPO {HPO_TAG}"}]})
    direct = collections.defaultdict(set)
    for e in g["edges"]:
        if e["type"] == "disease_has_phenotype":
            direct[e["source"]].add(e["target"])
    for d in sorted(direct):
        up = set().union(*[anc_of.get(t, set()) for t in direct[d]]) - direct[d]
        for t in sorted(up):
            n_inf += 1
            edges.append({"id": f"disease_has_phenotype_inferred:{d}->{t}", "type": "disease_has_phenotype_inferred", "source": d, "target": t,
                          "evidence_type": "inferred", "evidence": [{"source": f"propagated up the HPO is_a tree, {HPO_TAG}"}]})
    meta = {"derived_from": "data/graph.json", "hpo_release": HPO_TAG, "hpo_url": HPO_URL, "dropped_edge_types": sorted(DROP_EDGE_TYPES),
            "excluded_roots": sorted(ROOTS), "added_phenotype_nodes": len(new_terms), "phenotype_is_a_edges": n_is_a,
            "disease_has_phenotype_inferred_edges": n_inf, "terms_not_in_hpo": missing, "terms_renamed_via_alt_id": renamed,
            "terms_obsolete": obsolete, "note": "Training file only. data/graph.json is unchanged and is what the app reads."}
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    Path(a.out).write_text(json.dumps({"meta": meta, "nodes": nodes, "edges": edges}, ensure_ascii=False), encoding="utf-8")
    txt = {t: {"name": terms[canon.get(t, t)]["name"], "synonyms": terms[canon.get(t, t)]["synonyms"], "definition": terms[canon.get(t, t)]["def"],
               "parents": [p for p in terms[canon.get(t, t)]["parents"] if p in keep_terms]} for t in sorted(keep_terms) if canon.get(t, t)}
    Path(a.terms_out).write_text(json.dumps({"hpo_release": HPO_TAG, "terms": txt}, ensure_ascii=False), encoding="utf-8")
    print(f"wrote {a.out}: {len(nodes)} nodes ({len(new_terms)} ancestor terms added), {len(edges)} edges "
          f"(+{n_is_a} phenotype_is_a, +{n_inf} inferred disease->ancestor)")
    print(f"symptom terms not found in HPO: {len(missing)}; renamed via alt_id: {len(renamed)}; obsolete: {len(obsolete)}")
    print(f"wrote {a.terms_out}: text for {len(txt)} terms")


if __name__ == "__main__":
    main()
