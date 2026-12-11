from datetime import datetime, timedelta, timezone
from fastapi.testclient import TestClient
from atlas import live
from atlas.api import app

c = TestClient(app)
D = lambda n: (datetime.now(timezone.utc) - timedelta(days=n)).strftime("%Y-%m-%d")


def test_iso_parsing_and_precision():
    assert live._iso("2026 Nov 12") == ("2026-11-12", "day")
    assert live._iso("2026-11") == ("2026-11-01", "month")
    assert live._iso("2026")[1] == "year" and live._iso("soon") == (None, None) and live._iso(None) == (None, None)


def test_watch_flags_new_filters_window_and_reports_failures(monkeypatch):
    t = {"ok": True, "items": [{"nct": "NCT1", "last_update": D(3)}, {"nct": "NCT2", "last_update": D(200)}, {"nct": "NCT3", "last_update": None}]}
    monkeypatch.setattr(live, "trials", lambda name, n=10, status=live.ACTIVE, country=None: t if status == live.ACTIVE else {"ok": False, "error": "x"})
    monkeypatch.setattr(live, "papers", lambda name, n=10, days=365: {"ok": True, "items": [{"pmid": "1", "date": datetime.now(timezone.utc).strftime("%Y %b %d")}, {"pmid": "2", "date": "garbled"}]})
    w = live.watch({"label": "X disease", "aliases": []}, days=60, since=D(10))
    assert [i["nct"] for i in w["trials_updated"]["items"]] == ["NCT1"]          # old and undated trials are not "recent changes"
    assert w["trials_updated"]["items"][0]["is_new"] is True
    assert w["unreachable"] == ["upcoming_trials_updated"]                          # a dead source is reported, not treated as empty
    assert [i["is_new"] for i in w["papers"]["items"]] == [True, False] and w["n_new"] == 2
    assert live.watch({"label": "X", "aliases": []}, 60, since="not a date")["since"] is None


def test_watch_endpoint_survives_total_network_failure(monkeypatch):
    monkeypatch.setattr(live, "_get", lambda *a, **k: (_ for _ in ()).throw(OSError("blocked")))
    live._cache.clear()
    j = c.get("/api/disease/MONDO:0009265/watch").json()
    assert set(j["unreachable"]) == {"trials_updated", "upcoming_trials_updated", "papers"} and j["n_new"] == 0


def test_digest_route_is_honest_when_no_digest_exists(tmp_path, monkeypatch):
    from atlas import api
    monkeypatch.setattr(api, "ROOT", tmp_path)
    j = c.get("/api/digest").json()
    assert j["loaded"] is False and "No weekly digest" in j["note"]


def test_make_digest_records_failures_per_disease(tmp_path, monkeypatch):
    import subprocess, sys, json
    from pathlib import Path
    root = Path(__file__).resolve().parent.parent
    code = ("import sys; sys.path.insert(0, %r); from atlas import live\n"
            "live.watch = lambda n, d, s, k: {'papers': {'ok': True, 'items': [{'pmid': '1'}]}, 'trials_updated': {'ok': False}, 'upcoming_trials_updated': {'ok': True, 'items': []}, 'unreachable': ['trials_updated']}\n"
            "sys.argv = ['x', '--limit', '3', '--pause', '0']\n"
            "exec(open(%r).read(), {'__file__': %r, '__name__': '__main__'})\n") % (str(root), str(root / "scripts/make_digest.py"), str(root / "scripts/make_digest.py"))
    before = (root / "data/digest.json").read_text() if (root / "data/digest.json").exists() else None
    try:
        r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, cwd=str(root))
        assert r.returncode != 0 and "every lookup" in r.stderr + r.stdout            # all sources failing is not published as a quiet digest
        assert json.loads((root / "data/digest.json").read_text())["diseases"]
    finally:
        (root / "data/digest.json").write_text(before) if before is not None else (root / "data/digest.json").unlink(missing_ok=True)
