#!/usr/bin/env python3
"""Weekly digest: newest papers and trial updates for every disease, from the live sources, saved to data/digest.json and served at /api/digest.
Unverified from the build sandbox (it cannot reach ClinicalTrials.gov or PubMed). A source that fails is recorded as unreachable for that disease, never as empty.

  python scripts/make_digest.py [--days 30] [--limit 107]"""
import argparse, json, sys, time
from datetime import datetime, timezone
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from atlas import live
from atlas.store import Atlas

ap = argparse.ArgumentParser(); ap.add_argument("--days", type=int, default=30); ap.add_argument("--limit", type=int, default=1000); ap.add_argument("--pause", type=float, default=0.5)
a = ap.parse_args()
A = Atlas(ROOT / "data/graph.json")
diseases = [n for n in A.nodes.values() if n["type"] == "disease"][: a.limit]
out, failed = {}, 0
for i, n in enumerate(diseases, 1):
    try:
        w = live.watch(n, a.days, None, 8)
    except Exception as e:
        out[n["id"]] = {"label": n["label"], "error": f"{type(e).__name__}: {str(e)[:80]}"}; failed += 1; continue
    keep = lambda b: (b.get("items") or [])[:8] if isinstance(b, dict) and b.get("ok") else []
    out[n["id"]] = {"label": n["label"], "papers": keep(w["papers"]), "trials_updated": keep(w["trials_updated"]), "upcoming": keep(w["upcoming_trials_updated"]), "unreachable": w["unreachable"]}
    failed += bool(w["unreachable"])
    print(f"[{i}/{len(diseases)}] {n['label']}: {len(out[n['id']]['papers'])} papers, {len(out[n['id']]['trials_updated'])} trial updates" + (f"  UNREACHABLE {w['unreachable']}" if w["unreachable"] else ""), flush=True)
    time.sleep(a.pause)
(ROOT / "data").mkdir(exist_ok=True)
(ROOT / "data/digest.json").write_text(json.dumps({"generated_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "window_days": a.days, "diseases": out,
                                                    "note": "Live records from ClinicalTrials.gov and PubMed, not vetted by the atlas."}, indent=1))
print(f"wrote data/digest.json ({len(out)} diseases, {failed} with a source problem)")
if failed == len(diseases): sys.exit("every lookup failed; not a useful digest")
