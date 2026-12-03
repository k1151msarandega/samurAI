#!/usr/bin/env python3
"""One command from raw sources to a finished graph. Each step skips itself if its inputs/keys are missing.

  python scripts/run_pipeline.py            # everything available
  python scripts/run_pipeline.py --quick    # small sample (3 diseases, 30 papers) to check your setup
"""
import os, subprocess, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PY = sys.executable
quick = "--quick" in sys.argv
has_llm = bool(os.getenv("WATSONX_API_KEY") and os.getenv("WATSONX_PROJECT_ID") or os.getenv("OPENAI_API_KEY") or os.getenv("GEMINI_API_KEY"))


def run(title, *cmd, ok=True):
    print(f"\n=== {title}")
    r = subprocess.run([PY, *cmd], cwd=ROOT)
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
print("\nDone. Start the API:  uvicorn atlas.api:app --port 8000")
