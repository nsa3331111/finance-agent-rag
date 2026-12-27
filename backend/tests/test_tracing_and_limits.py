import pytest
from fastapi.testclient import TestClient

from app import api, tracing
from app.agent import ask
from app.api import app
from app.limits import AnswerCache, RateLimiter

client = TestClient(app)


@pytest.fixture(autouse=True)
def fresh_cache():
    api.cache.clear()
    yield
    api.cache.clear()


# ---------------------------------------------------------------- tracing


def test_every_answer_has_a_trace_with_the_steps():
    r = client.post("/api/ask", json={"question": "Why is rent up this month?"})
    tid = r.headers["X-Trace-Id"]
    assert r.json()["trace_id"] == tid
    t = client.get(f"/api/traces/{tid}").json()
    names = [s["name"] for s in t["spans"]]
    for step in ("cache.lookup", "guard.input", "agent.answer", "tool.find_accounts", "tool.get_variance", "guard.output", "verifier"):
        assert step in names
    tools = [s for s in t["spans"] if s["name"].startswith("tool.")]
    answer_span = next(s for s in t["spans"] if s["name"] == "agent.answer")
    assert all(s["parent"] == answer_span["index"] for s in tools)  # tool calls nest under the agent step
    assert t["attributes"]["status"] == "verified" and t["attributes"]["cached"] is False


def test_trace_holds_no_question_or_answer_text():
    r = client.post("/api/ask", json={"question": "Why is rent up? Mail sam.kumar@meridian-demo.ae"}).json()
    text = str(client.get(f"/api/traces/{r['trace_id']}").json())
    assert "sam.kumar" not in text and "why is rent" not in text.lower()


def test_unknown_trace_is_404():
    assert client.get("/api/traces/nope").status_code == 404


def test_ask_outside_the_api_still_gets_a_trace():
    r = ask("Why is rent up this month?")
    assert r.trace_id and tracing.STORE.get(r.trace_id)["name"] == "ask"


def test_spans_export_to_opentelemetry():
    sdk = pytest.importorskip("opentelemetry.sdk.trace")
    from opentelemetry.sdk.trace.export import SimpleSpanProcessor
    from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

    exporter = InMemorySpanExporter()
    provider = sdk.TracerProvider()
    provider.add_span_processor(SimpleSpanProcessor(exporter))
    tracing.set_otel_tracer(provider.get_tracer("test"))
    try:
        ask("Why is rent up this month?")
    finally:
        tracing.set_otel_tracer(None)
    spans = exporter.get_finished_spans()
    root = next(s for s in spans if s.name == "ask")
    verifier = next(s for s in spans if s.name == "verifier")
    tool = next(s for s in spans if s.name == "tool.find_accounts")
    answer = next(s for s in spans if s.name == "agent.answer")
    assert verifier.parent.span_id == root.context.span_id
    assert tool.parent.span_id == answer.context.span_id
    assert verifier.context.trace_id == root.context.trace_id


def test_a_failing_tracer_does_not_break_the_answer():
    class Broken:
        def start_span(self, *a, **k):
            raise RuntimeError("collector down")

    tracing.set_otel_tracer(Broken())
    try:
        assert ask("Why is rent up this month?").verdict["status"] == "verified"
    finally:
        tracing.set_otel_tracer(None)


# ------------------------------------------------------------ rate limit


def test_rate_limiter_allows_a_burst_then_refills():
    now = [0.0]
    rl = RateLimiter(3, clock=lambda: now[0])
    assert [rl.allow("a")[0] for _ in range(4)] == [True, True, True, False]
    assert rl.allow("b")[0] is True  # per client
    ok, wait = rl.allow("a")
    assert not ok and 19 < wait <= 20  # one token every 20 s at 3 a minute
    now[0] += 20
    assert rl.allow("a")[0] is True


def test_api_returns_429_with_retry_after(monkeypatch):
    monkeypatch.setattr(api, "limiter", RateLimiter(2))
    codes = [client.post("/api/ask", json={"question": f"What is rent? {i}"}).status_code for i in range(3)]
    assert codes == [200, 200, 429]
    r = client.post("/api/ask", json={"question": "What is rent?"})
    assert r.status_code == 429 and int(r.headers["Retry-After"]) >= 1


def test_zero_turns_the_limit_off():
    rl = RateLimiter(0)
    assert all(rl.allow("a")[0] for _ in range(100))


# ------------------------------------------------------------------ cache


def test_cache_serves_the_same_question_once_computed(monkeypatch):
    calls = []
    real = api.ask
    monkeypatch.setattr(api, "ask", lambda q, tamper_answer=False: calls.append(q) or real(q, tamper_answer))
    a = client.post("/api/ask", json={"question": "Why is rent up this month?"}).json()
    b = client.post("/api/ask", json={"question": "  why is RENT up this month?  "}).json()
    assert len(calls) == 1 and a["cached"] is False and b["cached"] is True
    assert b["answer"] == a["answer"] and b["cached_from_trace"] == a["trace_id"] and b["trace_id"] != a["trace_id"]


def test_gate_test_requests_are_never_cached():
    client.post("/api/ask", json={"question": "Why is rent up this month?"})
    r = client.post("/api/ask", json={"question": "Why is rent up this month?", "tamper": True}).json()
    assert r["status"] == "held" and r["cached"] is False


def test_cache_expires_and_evicts():
    now = [0.0]
    c = AnswerCache(10, max_entries=2, clock=lambda: now[0])
    c.put("a", {"x": 1})
    c.put("b", {"x": 2})
    c.put("c", {"x": 3})
    assert c.get("a") is None and c.get("c") == {"x": 3}
    now[0] = 11
    assert c.get("c") is None


def test_cache_key_has_no_personal_data():
    from app.guardrails import redact
    from app.limits import cache_key

    assert cache_key("mock", redact("rent? mail a@b.com")) == cache_key("mock", redact("rent? mail c@d.org"))
