#!/usr/bin/env python3
"""Gate for the data refresh: refuse to publish a graph that is smaller or emptier than the committed one.
Exit 0 = safe to commit. Prints what is loaded and what is still missing (the 'not ingested' banner), so the log shows whether the refresh helped.

  python scripts/check_graph.py [data/graph.json]
"""
import json, sys
from collections import Counter
from pathlib import Path

FLOORS = {"diseases": 100, "edges": 1500}
path = Path(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent / "data" / "graph.json")


def check(g):
    """Return (problems, summary) for a loaded graph dict."""
    m, edges = g.get("meta", {}), g.get("edges", [])
    types = Counter(e.get("evidence_type") for e in edges)
    problems = []
    n_dis = sum(1 for n in g.get("nodes", []) if n.get("type") == "disease")
    if n_dis < FLOORS["diseases"]: problems.append(f"only {n_dis} diseases (floor {FLOORS['diseases']})")
    if len(edges) < FLOORS["edges"]: problems.append(f"only {len(edges)} edges (floor {FLOORS['edges']})")
    for need in ("observed", "inferred"):
        if not types.get(need): problems.append(f"no '{need}' edges")
    if not m.get("sources_loaded"): problems.append("meta.sources_loaded is empty")
    if any(e.get("evidence_type") in (None, "") for e in edges): problems.append("edges without an evidence_type")
    return problems, {"diseases": n_dis, "edges": len(edges), "evidence": dict(types), "built_at": m.get("built_at"),
                      "loaded": m.get("sources_loaded", []), "not_loaded": m.get("sources_not_loaded", [])}


if __name__ == "__main__":
    probs, summ = check(json.loads(path.read_text()))
    print(json.dumps(summ, indent=2))
    if probs:
        print("REFUSING to publish:", "; ".join(probs)); sys.exit(1)
    print("Graph looks sane.")
