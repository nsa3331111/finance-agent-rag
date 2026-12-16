"""The Bedrock tool loop, run against a scripted fake model so it is tested without AWS."""

import app.agent as agent


class FakeBedrock:
    """Replays a scripted conversation: ask for a variance, then answer with the given final text."""

    def __init__(self, final_text):
        self.final_text = final_text
        self.calls = 0

    def converse(self, **kwargs):
        self.calls += 1
        if self.calls == 1:
            content = [{"toolUse": {"toolUseId": "t1", "name": "get_variance", "input": {"account": "6100", "basis": "prior"}}}]
            return {"output": {"message": {"role": "assistant", "content": content}}, "stopReason": "tool_use"}
        tool_result = kwargs["messages"][-1]["content"][0]["toolResult"]["content"][0]["json"]["result"]
        assert tool_result["variance_amount"] == "AED 80,000"
        return {"output": {"message": {"role": "assistant", "content": [{"text": self.final_text}]}}, "stopReason": "end_turn"}


def _run(monkeypatch, text):
    fake = FakeBedrock(text)
    monkeypatch.setenv("AGENT_MODE", "bedrock")
    monkeypatch.setenv("BEDROCK_MODEL_ID", "test-model")
    monkeypatch.setattr(agent, "_bedrock_client", lambda: fake)
    return agent.ask("Why is rent up?"), fake


def test_tool_loop_and_verified_answer(monkeypatch):
    result, fake = _run(monkeypatch, "Rent and lease is up AED 80,000 (+43.2%) against the prior month [ledger:6100, materiality#2]. A new Abu Dhabi warehouse lease started on 1 November [driver:6100].")
    assert fake.calls == 2
    assert result.verdict["status"] == "verified"


def test_model_that_invents_a_figure_is_held(monkeypatch):
    result, _ = _run(monkeypatch, "Rent and lease is up AED 95,000 (+51.4%) against the prior month [ledger:6100].")
    assert result.verdict["status"] == "held"


def test_model_that_invents_a_driver_citation_is_held(monkeypatch):
    result, _ = _run(monkeypatch, "Rent is up AED 80,000 [ledger:6100] because of a new office [driver:6300].")
    assert result.verdict["status"] == "held"
