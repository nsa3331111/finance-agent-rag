"""local mode: the real OpenAI SDK against an OpenAI-compatible server on 127.0.0.1, as Ollama or vLLM would serve it."""

import pytest

import app.agent as agent
from tests.fake_openai_server import FakeChatServer

RENT_ANSWER = (
    "Rent and lease is up AED 80,000 (+43.2%) against the prior month [ledger:6100, materiality#2]. "
    "A new Abu Dhabi warehouse lease started on 1 November [driver:6100]."
)


@pytest.fixture
def local_env(monkeypatch):
    monkeypatch.setenv("AGENT_MODE", "local")
    monkeypatch.setenv("LOCAL_LLM_MODEL", "qwen2.5:7b-instruct")
    monkeypatch.delenv("ALLOW_REMOTE_LLM", raising=False)
    return monkeypatch


def test_tool_loop_over_http_releases_a_verified_answer(local_env):
    with FakeChatServer([{"tool": "get_variance", "args": {"account": "6100", "basis": "prior"}}, {"text": RENT_ANSWER}]) as srv:
        local_env.setenv("LOCAL_LLM_BASE_URL", srv.url)
        result = agent.ask("Why is rent up?")
    assert result.mode == "local"
    assert result.verdict["status"] == "verified"
    first, second = srv.requests[0]["body"], srv.requests[1]["body"]
    assert srv.requests[0]["path"] == "/v1/chat/completions"
    assert first["model"] == "qwen2.5:7b-instruct" and first["temperature"] == 0
    assert [t["function"]["name"] for t in first["tools"]] == [s["toolSpec"]["name"] for s in agent.TOOL_SPECS]
    tool_msg = second["messages"][-1]
    assert tool_msg["role"] == "tool" and '"variance_amount": "AED 80,000"' in tool_msg["content"]


def test_a_local_model_that_invents_a_figure_is_held(local_env):
    wrong = RENT_ANSWER.replace("AED 80,000", "AED 85,000")
    with FakeChatServer([{"tool": "get_variance", "args": {"account": "6100", "basis": "prior"}}, {"text": wrong}]) as srv:
        local_env.setenv("LOCAL_LLM_BASE_URL", srv.url)
        result = agent.ask("Why is rent up?")
    assert result.verdict["status"] == "held"
    failed = [c["name"] for c in result.verdict["checks"] if not c["passed"]]
    assert failed == ["figures_match_ledger"]


def test_an_answer_citing_a_tool_it_never_called_is_held(local_env):
    with FakeChatServer([{"text": RENT_ANSWER}]) as srv:  # answers without calling any tool
        local_env.setenv("LOCAL_LLM_BASE_URL", srv.url)
        result = agent.ask("Why is rent up?")
    assert result.verdict["status"] == "held"


@pytest.mark.parametrize(
    "url",
    ["http://localhost:11434/v1", "http://127.0.0.1:8000/v1", "http://ollama:11434/v1", "http://10.0.4.7:8000/v1", "http://192.168.1.20:11434/v1", "http://172.20.0.3:8000/v1"],
)
def test_private_endpoints_are_allowed(local_env, url):
    agent.check_local_endpoint(url)


@pytest.mark.parametrize("url", ["https://api.openai.com/v1", "https://my-vllm.example.com/v1", "http://8.8.8.8/v1", "http://172.32.0.1/v1"])
def test_public_endpoints_are_refused(local_env, url):
    with pytest.raises(RuntimeError, match="refuses the model endpoint"):
        agent.check_local_endpoint(url)


def test_remote_endpoint_needs_explicit_override(local_env):
    local_env.setenv("ALLOW_REMOTE_LLM", "1")
    agent.check_local_endpoint("https://my-vllm.example.com/v1")


def test_refused_endpoint_stops_before_any_request(local_env):
    local_env.setenv("LOCAL_LLM_BASE_URL", "https://api.openai.com/v1")
    with pytest.raises(RuntimeError, match="refuses"):
        agent.ask("Why is rent up?")
