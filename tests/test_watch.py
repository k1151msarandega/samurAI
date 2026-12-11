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
