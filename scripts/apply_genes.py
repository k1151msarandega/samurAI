#!/usr/bin/env python3
"""Merge data/remote/genes.json into data/graph.json (gene node details + BioGRID edges). Safe to re-run. Run AFTER build_graph.py.  python scripts/apply_genes.py"""
import json
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent


def apply(g, d):
    nodes = {n["id"]: n for n in g["nodes"]}
    n_ann = 0
    for sym, rec in d.get("genes", {}).items():
        n = nodes.get("GENE:" + sym)
        if n and rec:
            n.update({k: v for k, v in rec.items() if v not in (None, "", [])}); n_ann += 1
    g["edges"] = [e for e in g["edges"] if e["type"] != "gene_interacts_gene"]
    n_e = 0
    for it in d.get("interactions", []):
        a, b = "GENE:" + it["a"], "GENE:" + it["b"]
        if a in nodes and b in nodes:
            phys = it.get("system_type") == "physical"
            g["edges"].append({"id": f"gene_interacts_gene:{a}->{b}", "type": "gene_interacts_gene", "source": a, "target": b, "evidence_type": "curated",
                               "confidence": 0.75 if phys else 0.6,
                               "evidence": [{"source": "BioGRID", "system_type": it.get("system_type"), "system": it.get("system"), "ref": f"PMID:{p}",
                                             "url": f"https://pubmed.ncbi.nlm.nih.gov/{p}/", "retrieved": d.get("retrieved")} for p in it.get("pmids", [])[:5]] or
                                            [{"source": "BioGRID", "system_type": it.get("system_type"), "retrieved": d.get("retrieved")}]}); n_e += 1
    loaded = [s for s in g["meta"]["sources_loaded"] if not s.startswith(("UniProt", "BioGRID"))]
    if n_ann:
        loaded.append(f"UniProt / AlphaFold DB / Open Targets gene details ({n_ann} genes, retrieved {d.get('retrieved')})")
    if n_e:
        loaded.append(f"BioGRID interactions ({n_e} gene pairs)")
    g["meta"]["sources_loaded"] = loaded
    g["meta"]["sources_not_loaded"] = [s for s in g["meta"]["sources_not_loaded"] if not any(w in s for w in (("UniProt", "AlphaFold", "Open Targets") if n_ann else ()) + (("BioGRID",) if n_e else ()))]
    g["meta"]["counts"]["edges"] = len(g["edges"])
    return n_ann, n_e


if __name__ == "__main__":
    gp = ROOT / "data/graph.json"
    g = json.loads(gp.read_text(encoding="utf-8"))
    a, e = apply(g, json.loads((ROOT / "data/remote/genes.json").read_text(encoding="utf-8")))
    gp.write_text(json.dumps(g, ensure_ascii=False), encoding="utf-8"); print(f"annotated {a} genes, added {e} BioGRID edges")
