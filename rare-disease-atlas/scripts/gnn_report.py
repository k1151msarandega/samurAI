#!/usr/bin/env python3
"""Repeat the held-out GNN test over several random splits and record mean/sd next to the phenotype baseline.
One split on ~110 links is noisy; this is the number to quote.   python scripts/gnn_report.py --seeds 1 2 3 4 5 [--epochs 150]
Writes data/remote/gnn_eval.json (read by scripts/apply_gnn.py)."""
import argparse, json, re, statistics as st, subprocess, sys, tempfile
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
ap = argparse.ArgumentParser(); ap.add_argument("--seeds", type=int, nargs="+", default=[1, 2, 3, 4, 5]); ap.add_argument("--epochs", type=int, default=150)
a = ap.parse_args(); rows = []
for s in a.seeds:
    out = subprocess.run([sys.executable, str(ROOT / "scripts/train_gnn.py"), "--seed", str(s), "--epochs", str(a.epochs), "--out", tempfile.mktemp(suffix=".json")], capture_output=True, text=True).stdout
    m = re.search(r"GNN AUC ([\d.]+)\s+phenotype-similarity baseline AUC ([\d.]+)", out)
    if not m: raise SystemExit("training failed for seed %s:\n%s" % (s, out[-600:]))
    rows.append({"seed": s, "gnn": float(m[1]), "baseline": float(m[2])}); print(rows[-1])
g, b = [r["gnn"] for r in rows], [r["baseline"] for r in rows]
res = {"splits": rows, "gnn_mean": round(st.mean(g), 3), "gnn_sd": round(st.pstdev(g), 3), "baseline_mean": round(st.mean(b), 3), "baseline_sd": round(st.pstdev(b), 3),
       "gnn_beats_baseline": st.mean(g) > st.mean(b)}
(ROOT / "data/remote").mkdir(parents=True, exist_ok=True); (ROOT / "data/remote/gnn_eval.json").write_text(json.dumps(res, indent=1))
print(f"GNN {res['gnn_mean']} ± {res['gnn_sd']}  vs baseline {res['baseline_mean']} ± {res['baseline_sd']}  over {len(rows)} splits")
