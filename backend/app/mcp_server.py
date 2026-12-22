"""MCP server: exposes the close agent's tools to any MCP client (Claude Desktop, Claude Code, VS Code, agents).

The same rule holds here as in the app: the model proposes; code decides. A client can call the raw tools
(policy search, ledger lookups) or ask_close_agent, which runs the full agent and returns its answer only
together with the verifier's status and checks, so a held answer is never passed off as a released one.

Run it:
    python -m app.mcp_server                  # stdio, for Claude Desktop / Claude Code
    python -m app.mcp_server --http           # Streamable HTTP on http://127.0.0.1:8001/mcp
"""

from __future__ import annotations

import argparse
from typing import Literal

from mcp.server.mcpserver import MCPServer
from mcp.types import ToolAnnotations

from . import __version__, settings
from .agent import ask, variance_review
from .data import PERIOD, chunk_by_id, load_chunks
from .tools import Evidence, tool_find_accounts, tool_get_variance, tool_list_material, tool_search_policies

READ_ONLY = ToolAnnotations(readOnlyHint=True, idempotentHint=True, openWorldHint=False)

mcp = MCPServer(
    name="finance-agent-rag",
    version=__version__,
    instructions=(
        f"Month-end close tools for Meridian Trading FZE, a synthetic demo company, period {PERIOD}. "
        "Figures come only from the ledger tools; copy amounts exactly as returned and cite the ids they give "
        "(e.g. [ledger:6100], [materiality#2]). Prefer ask_close_agent for a checked answer: it returns status "
        "'verified' or 'held', and a held answer must not be presented as fact."
    ),
)


@mcp.tool(annotations=READ_ONLY)
def search_policies(query: str, k: int = 3) -> dict:
    """Search the finance policies (materiality, close calendar, accruals, FX revaluation, intercompany,
    revenue recognition). Returns policy sections with citable ids such as 'materiality#2'."""
    return {"sections": tool_search_policies(Evidence(), query, k=max(1, min(k, 8)))}


@mcp.tool(annotations=READ_ONLY)
def find_accounts(query: str) -> dict:
    """Find trial-balance accounts matching a name or code, e.g. 'rent' or '6100'."""
    return {"accounts": tool_find_accounts(Evidence(), query)}


@mcp.tool(annotations=READ_ONLY)
def get_variance(account: str, basis: Literal["prior", "budget"] = "prior") -> dict:
    """An account's balance, comparison balance, variance, materiality decision, CFO escalation flag and the
    owner's explanation. basis is 'prior' (vs prior month) or 'budget'."""
    return tool_get_variance(Evidence(), account, basis)


@mcp.tool(annotations=READ_ONLY)
def list_material_variances() -> dict:
    """Every variance the materiality policy requires to be explained this month."""
    return {"variances": tool_list_material(Evidence())}


@mcp.tool(annotations=ToolAnnotations(readOnlyHint=True, openWorldHint=False))
def ask_close_agent(question: str) -> dict:
    """Ask the close agent a question. It answers from policy and ledger tools only, then the verifier checks
    every figure and citation. Returns the answer with status 'verified' or 'held', the checks, and sources."""
    if not 3 <= len(question) <= 500:
        return {"error": "question must be 3 to 500 characters"}
    result = ask(question).to_dict()
    return {
        "status": result["status"],
        "answer": result["answer"],
        "checks": result["checks"],
        "sources": [s["id"] for s in result["sources"]],
        "mode": result["mode"],
    }


@mcp.tool(annotations=ToolAnnotations(readOnlyHint=True, openWorldHint=False))
def run_variance_review() -> dict:
    """The working-day-4 variance review: every account against prior month and budget, with verified
    commentary for each line that must be explained. Returns the summary and the material lines."""
    review = variance_review()
    material = [
        {k: r[k] for k in ("account", "name", "basis", "variance_amount", "variance_pct", "escalate_to_cfo", "commentary")}
        | {"status": r["verification"]["status"]}
        for r in review["rows"]
        if r["material"]
    ]
    return {"period": review["period"], "mode": review["mode"], "summary": review["summary"], "material_lines": material}


@mcp.resource("policy://index", name="policy-index", mime_type="application/json")
def policy_index() -> list[dict]:
    """Every citable policy section: its id, the resource URI for its text, document and heading."""
    return [
        {"id": c.id, "uri": f"policy://{c.id.replace('#', '/')}", "document": c.doc_title, "section": c.heading}
        for c in load_chunks()
    ]


@mcp.resource("policy://{document}/{number}", name="policy-section", mime_type="text/markdown")
def policy_section(document: str, number: str) -> str:
    """The full text of one policy section; policy://materiality/2 is the section cited as materiality#2."""
    chunk = chunk_by_id(f"{document}#{number}")
    if chunk is None:
        raise ValueError(f"unknown policy section {document}#{number}")
    return f"# {chunk.doc_title}: {chunk.heading}\n\n{chunk.text}"


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="finance-agent-rag MCP server")
    parser.add_argument("--http", action="store_true", help="serve Streamable HTTP instead of stdio")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8001)
    args = parser.parse_args(argv)
    settings.mode()  # fail early on a bad environment rather than on the first call
    if args.http:
        mcp.run("streamable-http", host=args.host, port=args.port)
    else:
        mcp.run("stdio")


if __name__ == "__main__":
    main()
