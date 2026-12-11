#!/usr/bin/env python3
"""Check that every patient-group link resolves (HTTP status only). It does NOT check that the group is real, active or right for a disease:
that still needs a human. Writes data/link_check.json.   python scripts/check_links.py"""
import json, sys, time, urllib.request
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
groups = json.loads((ROOT / "data/curated/patient_groups.json").read_text())
rows = groups if isinstance(groups, list) else next((v for k, v in groups.items() if isinstance(v, list)), [])
out, bad = [], 0
for g in rows:
    url = g.get("url")
    if not url: continue
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "rare-disease-atlas-linkcheck/1.0"}, method="GET")
        with urllib.request.urlopen(req, timeout=20) as r: status = r.status
    except Exception as e:
        status = getattr(e, "code", None) or f"{type(e).__name__}"
    ok = isinstance(status, int) and status < 400
    bad += not ok
    out.append({"id": g.get("id") or g.get("name"), "url": url, "status": status, "ok": ok})
    print(("OK  " if ok else "FAIL"), status, url); time.sleep(0.5)
(ROOT / "data/link_check.json").write_text(json.dumps({"checked": len(out), "failed": bad, "rows": out}, indent=1))
print(f"{len(out) - bad}/{len(out)} links resolve. A resolving link is not a verified group.")
