#!/usr/bin/env python3
"""Merge data/remote/gnn_predictions.json (+ gnn_eval.json) into an existing data/graph.json without a full rebuild.
Same edge format build_graph.py writes. Safe to re-run: old gnn_predicted edges are replaced.   python scripts/apply_gnn.py"""
import datetime, json
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
gp, ep = ROOT / "data/graph.json", ROOT / "data/remote"
g = json.loads(gp.read_text(encoding="utf-8")); pj = json.loads((ep / "gnn_predictions.json").read_text(encoding="utf-8"))
ev = json.loads((ep / "gnn_eval.json").read_text()) if (ep / "gnn_eval.json").exists() else None
meta = dict(pj["model"]); today = datetime.date.today().isoformat()
if ev: meta["multi_split_eval"] = ev
g["edges"] = [e for e in g["edges"] if e["type"] != "gnn_predicted"]
cid = {n["id"]: n.get("cluster") for n in g["nodes"]}; ids = {n["id"] for n in g["nodes"]}; n_added = 0
for p in pj["predictions"]:
    if p["source"] in ids and p["target"] in ids:
        i = f"gnn_predicted:{p['source']}->{p['target']}"
        g["edges"].append({"id": i, "type": "gnn_predicted", "source": p["source"], "target": p["target"], "evidence_type": "predicted",
                           "confidence": round(min(0.6, p["score"] * 0.6), 2), "score": p["score"], "novel": p.get("novel", True),
                           "same_cluster": cid.get(p["source"]) == cid.get(p["target"]),
                           "evidence": [{"source": "PyTorch Geometric GraphSAGE link predictor", "method": meta.get("method"), "held_out_auc": meta.get("test_auc"), "retrieved": today}]}); n_added += 1
g["meta"]["gnn"] = meta; g["meta"]["counts"]["edges"] = len(g["edges"])
g["meta"]["sources_loaded"] = [s for s in g["meta"]["sources_loaded"] if "GNN" not in s]
tail = f"; mean over {len(ev['splits'])} splits {ev['gnn_mean']} vs baseline {ev['baseline_mean']}" if ev else ""
g["meta"]["sources_loaded"].append(f"GNN link predictions (PyTorch Geometric GraphSAGE; held-out AUC {meta.get('test_auc')} vs phenotype baseline {meta.get('baseline_auc')}{tail})")
gp.write_text(json.dumps(g, ensure_ascii=False), encoding="utf-8"); print(f"added {n_added} predicted edges; graph now has {len(g['edges'])} edges")
