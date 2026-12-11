#!/usr/bin/env python3
"""AI-assisted graph growth: evaluate first, propose only if the evaluation holds up.

  python scripts/ai_growth.py eval    [--embedder offline|openai|gemini|watsonx] [--seeds 1 2 3 4 5]   -> data/eval/ai_growth.json
  python scripts/ai_growth.py propose [--embedder ...]                                                   -> data/remote/ai_edges.json (refuses unless the last eval said keep)

'offline' needs nothing. The others need OPENAI_API_KEY / GEMINI_API_KEY / WATSONX_API_KEY+WATSONX_PROJECT_ID. Report the result either way."""
import argparse, json, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from atlas import growth

ap = argparse.ArgumentParser()
ap.add_argument("cmd", choices=["eval", "propose"])
ap.add_argument("--embedder", default="offline", choices=list(growth.EMBEDDERS))
ap.add_argument("--seeds", type=int, nargs="+", default=[1, 2, 3, 4, 5])
ap.add_argument("--graph", default=str(ROOT / "data/graph.json"))
a = ap.parse_args()
g = json.loads(Path(a.graph).read_text(encoding="utf-8"))
emb = growth.EMBEDDERS[a.embedder]()
rep_path = ROOT / "data/eval/ai_growth.json"
if a.cmd == "eval":
    rep = growth.evaluate(g, emb, a.seeds)
    rep_path.parent.mkdir(parents=True, exist_ok=True); rep_path.write_text(json.dumps(rep, indent=1))
    for r in rep["splits"]: print(r)
    print(f"baseline {rep['baseline_mean']}  text-only {rep['text_mean']}  combined {rep['combined_mean']}  (combined beats baseline on {rep['combined_wins']} splits)\n{rep['verdict']}")
else:
    if not rep_path.exists() or not json.loads(rep_path.read_text()).get("keep") or json.loads(rep_path.read_text()).get("embedder") != emb.name:
        raise SystemExit("Refusing to propose edges: run `eval` with this embedder first, and it must say keep=true.")
    out = growth.propose(g, emb)
    (ROOT / "data/remote").mkdir(parents=True, exist_ok=True)
    (ROOT / "data/remote/ai_edges.json").write_text(json.dumps({"embedder": emb.name, "edges": out}, indent=1))
    print(f"{len(out)} candidate links written to data/remote/ai_edges.json (text_matched hypotheses)")
