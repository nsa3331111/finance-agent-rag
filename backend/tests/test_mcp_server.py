"""The MCP server, driven by a real MCP client connected in-process."""

import asyncio
import json

import pytest

mcp_sdk = pytest.importorskip("mcp")

import app.agent as agent  # noqa: E402
from app.mcp_server import mcp  # noqa: E402
from tests.test_azure_agent import FakeAzure  # noqa: E402


def _call(coro_fn):
    async def run():
        async with mcp_sdk.Client(mcp) as client:
            return await coro_fn(client)

    return asyncio.run(run())


def _json(result):
    assert not result.is_error, result
    return json.loads(result.content[0].text)


def test_lists_the_close_tools_all_read_only():
    tools = _call(lambda c: c.list_tools()).tools
    names = {t.name for t in tools}
    assert names == {"search_policies", "find_accounts", "get_variance", "list_material_variances", "ask_close_agent", "run_variance_review"}
    assert all(t.annotations.read_only_hint for t in tools)
    basis = next(t for t in tools if t.name == "get_variance").input_schema["properties"]["basis"]
    assert basis["enum"] == ["prior", "budget"]


def test_ledger_figures_come_through_unchanged():
    out = _json(_call(lambda c: c.call_tool("get_variance", {"account": "6100", "basis": "prior"})))
    assert out["variance_amount"] == "AED 80,000"
    assert out["cite_as"] == ["ledger:6100", "materiality#2", "driver:6100"]


def test_policy_search_returns_citable_ids():
    out = _json(_call(lambda c: c.call_tool("search_policies", {"query": "FX revaluation rate"})))
    assert out["sections"][0]["id"].startswith("fx_revaluation#")


def test_account_lookup_and_material_list():
    accounts = _json(_call(lambda c: c.call_tool("find_accounts", {"query": "rent"})))["accounts"]
    assert [a["account"] for a in accounts] == ["6100"]
    material = _json(_call(lambda c: c.call_tool("list_material_variances", {})))["variances"]
    assert len(material) == 9 and all(v["material"] for v in material)


def test_ask_close_agent_returns_a_verified_answer_with_its_checks():
    out = _json(_call(lambda c: c.call_tool("ask_close_agent", {"question": "Why is rent up this month?"})))
    assert out["status"] == "verified"
    assert "AED 80,000" in out["answer"]
    assert "ledger:6100" in out["sources"] or "materiality#2" in out["sources"]


def test_ask_close_agent_reports_held_when_the_model_invents_a_figure(monkeypatch):
    monkeypatch.setenv("AGENT_MODE", "azure")
    monkeypatch.setenv("AZURE_OPENAI_DEPLOYMENT", "test-deployment")
    monkeypatch.setattr(agent, "_azure_client", lambda: FakeAzure("Rent is up AED 95,000 (+51.4%) [ledger:6100]."))
    out = _json(_call(lambda c: c.call_tool("ask_close_agent", {"question": "Why is rent up?"})))
    assert out["status"] == "held"
    assert out["mode"] == "azure"


def test_variance_review_over_mcp():
    out = _json(_call(lambda c: c.call_tool("run_variance_review", {})))
    assert out["summary"]["lines_tested"] == 28
    assert len(out["material_lines"]) == out["summary"]["must_explain"]
    assert all(line["status"] == "verified" for line in out["material_lines"])


def test_policy_sections_are_readable_resources():
    index = json.loads(_call(lambda c: c.read_resource("policy://index")).contents[0].text)
    entry = next(e for e in index if e["id"] == "materiality#2")
    text = _call(lambda c: c.read_resource(entry["uri"])).contents[0].text
    assert text.startswith("# ") and "materiality" in entry["uri"]
