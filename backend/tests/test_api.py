from fastapi.testclient import TestClient

from app.api import app

client = TestClient(app)


def test_health():
    assert client.get("/api/health").json()["ok"] is True


def test_ask():
    r = client.post("/api/ask", json={"question": "Why is rent up this month?"}).json()
    assert r["status"] == "verified" and r["sources"] and r["ledger"]


def test_ask_validates_input():
    assert client.post("/api/ask", json={"question": ""}).status_code == 422


def test_variance_review():
    r = client.get("/api/variance-review").json()
    assert r["summary"] == {"lines_tested": 28, "must_explain": 9, "escalate_to_cfo": 1, "awaiting_explanation": 3, "held_by_verifier": 0}


def test_bedrock_without_model_id_returns_503(monkeypatch):
    monkeypatch.setenv("AGENT_MODE", "bedrock")
    monkeypatch.delenv("BEDROCK_MODEL_ID", raising=False)
    assert client.post("/api/ask", json={"question": "Why is rent up?"}).status_code == 503


def test_tampered_answer_is_held():
    r = client.post("/api/ask", json={"question": "Why is rent up this month?", "tamper": True}).json()
    assert r["status"] == "held"
    assert any(not c["passed"] and c["name"] == "figures_match_ledger" for c in r["checks"])
