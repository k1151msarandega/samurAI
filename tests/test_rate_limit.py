from fastapi.testclient import TestClient
from atlas import api

c = TestClient(api.app)
BODY = {"messages": [{"role": "user", "content": "Explain Pompe disease"}]}


def test_chat_is_limited_per_visitor_and_says_when_to_retry(monkeypatch):
    monkeypatch.setenv("ATLAS_RATE_DISABLE", "0"); monkeypatch.setenv("ATLAS_RATE_CHAT", "3"); api._hits.clear()
    h = {"x-forwarded-for": "9.9.9.9"}
    assert [c.post("/api/chat", json=BODY, headers=h).status_code for _ in range(3)] == [200, 200, 200]
    r = c.post("/api/chat", json=BODY, headers=h)
    assert r.status_code == 429 and "Retry-After" in r.headers and "wait" in r.json()["detail"]
    assert c.post("/api/chat", json=BODY, headers={"x-forwarded-for": "8.8.8.8"}).status_code == 200   # someone else is unaffected
    api._hits.clear()


def test_a_visitor_cannot_dodge_the_limit_by_faking_the_first_forwarded_address(monkeypatch):
    monkeypatch.setenv("ATLAS_RATE_DISABLE", "0"); monkeypatch.setenv("ATLAS_RATE_CHAT", "2"); api._hits.clear()
    codes = [c.post("/api/chat", json=BODY, headers={"x-forwarded-for": f"1.2.3.{i}, 7.7.7.7"}).status_code for i in range(3)]
    assert codes == [200, 200, 429]
    api._hits.clear()


def test_diagnose_is_tightly_limited(monkeypatch):
    monkeypatch.setenv("ATLAS_RATE_DISABLE", "0"); api._hits.clear()
    codes = [c.get("/api/chat/diagnose", headers={"x-forwarded-for": "5.5.5.5"}).status_code for _ in range(6)]
    assert codes[-1] == 429 and codes[:5] == [200] * 5
    api._hits.clear()
