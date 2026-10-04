#!/usr/bin/env python3
"""Write peer-reviewed plain-language explanations for every disease -> data/explanations.json.
The API serves these instantly (no keys needed at demo time). Needs OPENAI_API_KEY and/or GEMINI_API_KEY (+ optional ANTHROPIC_API_KEY).
  python scripts/precompute_explanations.py [--limit 20] [--workers 4]
"""
import argparse, concurrent.futures as cf, json, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from atlas.store import Atlas
from atlas import llm

ap = argparse.ArgumentParser()
ap.add_argument("--limit", type=int, default=0)
ap.add_argument("--workers", type=int, default=4)
a = ap.parse_args()
A = Atlas(ROOT / "data/graph.json")
ids = [n["id"] for n in sorted(A.nodes.values(), key=lambda n: -n.get("centrality", 0)) if n["type"] == "disease"][: a.limit or None]
out_f = ROOT / "data/explanations.json"
out = json.loads(out_f.read_text(encoding="utf-8")) if out_f.exists() else {}


def one(d):
    return d, llm.explain(A.action(d))


with cf.ThreadPoolExecutor(a.workers) as ex:
    for fut in cf.as_completed([ex.submit(one, d) for d in ids if d not in out]):
        try:
            d, x = fut.result()
            out[d] = x
            print(f"{len(out)}/{len(ids)} {A.nodes[d]['label'][:50]:50s} {x['status']} ({len(x['reviews'])} reviewers)")
        except Exception as e:
            print("  !", str(e)[:120])
out_f.write_text(json.dumps(out, indent=1, ensure_ascii=False), encoding="utf-8")
print("wrote", out_f)
