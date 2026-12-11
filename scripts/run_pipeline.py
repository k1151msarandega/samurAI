#!/usr/bin/env python3
"""One command from raw sources to a finished graph. Each step skips itself if its inputs/keys are missing.

  python scripts/run_pipeline.py            # everything available
  python scripts/run_pipeline.py --quick    # small sample (3 diseases, 30 papers) to check your setup
"""
import json, os, subprocess, sys, time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PY = sys.executable
quick = "--quick" in sys.argv
has_llm = bool(os.getenv("WATSONX_API_KEY") and os.getenv("WATSONX_PROJECT_ID") or os.getenv("OPENAI_API_KEY") or os.getenv("GEMINI_API_KEY"))


REPORT = []
CRITICAL = ("1/8", "2/8", "8/8")  # without these there is no usable graph; every other step may fail and the rest still runs


def run(title, *cmd, ok=True):
    print(f"\n=== {title}", flush=True)
    t0 = time.time()
    r = subprocess.run([PY, *cmd], cwd=ROOT)
    REPORT.append({"step": title, "script": " ".join(cmd), "exit_code": r.returncode, "seconds": round(time.time() - t0, 1), "critical": title.startswith(CRITICAL)})
    if r.returncode and ok:
        print(f"   (step ended with code {r.returncode}; continuing)")


run("1/8 download open datasets", "scripts/fetch_raw.py")
run("2/8 build base graph (HPO, MONDO, Reactome, ClinVar)", "scripts/build_graph.py")
run("3/8 live trials, papers, grants (+ trial site locations)", "scripts/ingest_remote.py", *(["--limit", "3"] if quick else []))
run("4/8 regional prevalence (Orphanet)", "scripts/ingest_extra.py", "prevalence")
if os.getenv("BRIGHTDATA_API_KEY") and has_llm:
    run("5/8 patient groups via BrightData", "scripts/ingest_extra.py", "groups", *(["--limit", "3"] if quick else []))
if has_llm:
    run("6/8 extract + peer-review claims from abstracts", "-m", "atlas.llm", "extract", "--max", "30" if quick else "150")
run("7/8 graph neural network (PyTorch Geometric)", "scripts/train_gnn.py", *(["--epochs", "60"] if quick else []))
run("7b  repeat the held-out test over several splits", "scripts/gnn_report.py", *(["--seeds", "1", "2", "--epochs", "60"] if quick else []))
run("8/8 rebuild graph with everything", "scripts/build_graph.py")
run("9a  re-attach GNN results (repeat-split numbers)", "scripts/apply_gnn.py")
run("9b  gene details: UniProt, AlphaFold, Open Targets, BioGRID", "scripts/ingest_genes.py", *(["--limit", "3"] if quick else []))
run("9c  merge gene details into the graph", "scripts/apply_genes.py")
if has_llm:
    run("explanations (peer-reviewed)", "scripts/precompute_explanations.py", *(["--limit", "10"] if quick else []))
(ROOT / "data").mkdir(exist_ok=True)
(ROOT / "data" / "refresh_report.json").write_text(json.dumps({"finished_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "steps": REPORT}, indent=2))
print("\n=== Step summary")
for x in REPORT: print(f"  {'OK  ' if not x['exit_code'] else 'FAIL'} {x['step']}  ({x['seconds']}s)" + ("  <- CRITICAL" if x["critical"] and x["exit_code"] else ""))
if any(x["critical"] and x["exit_code"] for x in REPORT):
    sys.exit("A critical step failed; the graph must not be published.")
print("\nDone. Start the API:  uvicorn atlas.api:app --port 8000")
