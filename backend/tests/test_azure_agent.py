"""The Azure OpenAI tool loop, run against a scripted fake client so it is tested without an Azure account."""

import json
from types import SimpleNamespace as NS

import app.agent as agent
from app import retrieval


def _completion(message, finish_reason):
    return NS(choices=[NS(message=message, finish_reason=finish_reason)], usage=NS(prompt_tokens=10, completion_tokens=5))


class FakeAzure:
    """Replays a scripted conversation: ask for a variance, then answer with the given final text."""

    def __init__(self, final_text):
        self.final_text = final_text
        self.calls = []
        self.chat = NS(completions=NS(create=self.create))

    def create(self, **kwargs):
        self.calls.append(kwargs)
        if len(self.calls) == 1:
            call = NS(id="c1", type="function", function=NS(name="get_variance", arguments=json.dumps({"account": "6100", "basis": "prior"})))
            return _completion(NS(content=None, tool_calls=[call]), "tool_calls")
        tool_msg = kwargs["messages"][-1]
        assert tool_msg["role"] == "tool" and tool_msg["tool_call_id"] == "c1"
        assert json.loads(tool_msg["content"])["result"]["variance_amount"] == "AED 80,000"
        return _completion(NS(content=self.final_text, tool_calls=None), "stop")


def _run(monkeypatch, text):
    fake = FakeAzure(text)
    monkeypatch.setenv("AGENT_MODE", "azure")
    monkeypatch.setenv("AZURE_OPENAI_DEPLOYMENT", "test-deployment")
    monkeypatch.setattr(agent, "_azure_client", lambda: fake)
    return agent.ask("Why is rent up?"), fake


def test_tools_are_offered_in_function_calling_format():
    names = [t["function"]["name"] for t in agent.AZURE_TOOLS]
    assert names == [s["toolSpec"]["name"] for s in agent.TOOL_SPECS]
    assert all(t["type"] == "function" and t["function"]["parameters"]["type"] == "object" for t in agent.AZURE_TOOLS)


def test_tool_loop_and_verified_answer(monkeypatch):
    result, fake = _run(monkeypatch, "Rent and lease is up AED 80,000 (+43.2%) against the prior month [ledger:6100, materiality#2]. A new Abu Dhabi warehouse lease started on 1 November [driver:6100].")
    assert len(fake.calls) == 2
    assert fake.calls[0]["model"] == "test-deployment"
    assert fake.calls[0]["temperature"] == 0 and fake.calls[0]["max_completion_tokens"] == 800
    assert result.mode == "azure"
    assert result.verdict["status"] == "verified"
    assert result.trace[0]["stop_reason"] == "tool_calls"


def test_reasoning_models_get_no_temperature(monkeypatch):
    monkeypatch.setenv("AZURE_OPENAI_TEMPERATURE", "none")
    _, fake = _run(monkeypatch, "Rent and lease is up AED 80,000 [ledger:6100].")
    assert "temperature" not in fake.calls[0]


def test_azure_variance_review_commentary_is_verified(monkeypatch):
    class FakeCommentary:
        def __init__(self):
            self.chat = NS(completions=NS(create=self.create))

        def create(self, **kwargs):
            facts = json.loads(kwargs["messages"][-1]["content"].split("\n\n", 1)[1])
            text = f"{facts['name']} moved {facts['variance_amount']} [{', '.join(facts['cite_as'])}]."
            return _completion(NS(content=text, tool_calls=None), "stop")

    monkeypatch.setenv("AGENT_MODE", "azure")
    monkeypatch.setenv("AZURE_OPENAI_DEPLOYMENT", "test-deployment")
    monkeypatch.setattr(agent, "_azure_client", FakeCommentary)
    review = agent.variance_review()
    assert review["mode"] == "azure"
    assert review["summary"]["must_explain"] == 9
    assert review["summary"]["held_by_verifier"] == 0


def test_model_that_invents_a_figure_is_held(monkeypatch):
    result, _ = _run(monkeypatch, "Rent and lease is up AED 95,000 (+51.4%) against the prior month [ledger:6100].")
    assert result.verdict["status"] == "held"


def test_model_that_invents_a_driver_citation_is_held(monkeypatch):
    result, _ = _run(monkeypatch, "Rent is up AED 80,000 [ledger:6100] because of a new office [driver:6300].")
    assert result.verdict["status"] == "held"


def test_missing_azure_settings_fail_with_a_clear_message(monkeypatch):
    monkeypatch.setenv("AGENT_MODE", "azure")
    monkeypatch.delenv("AZURE_OPENAI_ENDPOINT", raising=False)
    try:
        agent.ask("Why is rent up?")
    except RuntimeError as exc:
        assert "AZURE_OPENAI_ENDPOINT" in str(exc)
    else:
        raise AssertionError("expected a RuntimeError naming the missing setting")


def test_hybrid_retrieval_uses_azure_embeddings_in_azure_mode(monkeypatch):
    class FakeEmbeddings:
        def create(self, model, input, dimensions):
            # a crude bag-of-words vector, enough to show the fused ranking runs end to end
            words = ["rent", "fx", "accrual", "materiality", "intercompany", "revenue"]
            return NS(data=[NS(embedding=[float(w in input.lower()) + 0.01 for w in words])])

    monkeypatch.setenv("AGENT_MODE", "azure")
    monkeypatch.setenv("RETRIEVER", "hybrid")
    monkeypatch.setenv("AZURE_OPENAI_EMBEDDING_DEPLOYMENT", "emb")
    monkeypatch.setattr(agent, "_azure_client", lambda: NS(embeddings=FakeEmbeddings()))
    monkeypatch.setattr(retrieval, "_embedder", None)
    try:
        hits = retrieval.search("What is the FX revaluation rate?", 3)
        assert isinstance(retrieval._embedder, retrieval.AzureEmbedder)
        assert any(h.chunk.id.startswith("fx_revaluation") for h in hits)
    finally:
        retrieval._embedder = None


def test_real_openai_sdk_request_shape(monkeypatch):
    """Runs the real AzureOpenAI client against a local fake endpoint, to pin the URL, auth header and body."""
    import importlib.util

    import pytest

    openai = pytest.importorskip("openai")
    # openai 2.x ships on httpx; 3.x on its fork httpx2. Use whichever this SDK was built on.
    httpx = pytest.importorskip("httpx2" if importlib.util.find_spec("httpx2") else "httpx")
    seen = []

    def handler(request):
        seen.append(request)
        body = json.loads(request.content)
        if len(seen) == 1:
            msg = {"role": "assistant", "content": None, "tool_calls": [{"id": "c1", "type": "function", "function": {"name": "get_variance", "arguments": '{"account": "6100", "basis": "prior"}'}}]}
            finish = "tool_calls"
        else:
            assert body["messages"][-1]["role"] == "tool"
            msg = {"role": "assistant", "content": "Rent and lease is up AED 80,000 (+43.2%) against the prior month [ledger:6100, materiality#2]."}
            finish = "stop"
        return httpx.Response(200, json={"id": "x", "object": "chat.completion", "created": 0, "model": "m", "choices": [{"index": 0, "message": msg, "finish_reason": finish}], "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2}})

    client = openai.AzureOpenAI(api_key="k", azure_endpoint="https://example.openai.azure.com/", api_version="2024-10-21", http_client=httpx.Client(transport=httpx.MockTransport(handler)))
    monkeypatch.setenv("AGENT_MODE", "azure")
    monkeypatch.setenv("AZURE_OPENAI_DEPLOYMENT", "my-deployment")
    monkeypatch.setattr(agent, "_azure_client", lambda: client)
    result = agent.ask("Why is rent up?")
    assert result.verdict["status"] == "verified"
    assert seen[0].url.path == "/openai/deployments/my-deployment/chat/completions"
    assert seen[0].url.params["api-version"] == "2024-10-21"
    assert seen[0].headers["api-key"] == "k"
    assert json.loads(seen[0].content)["tools"][0]["function"]["name"] == "search_policies"
