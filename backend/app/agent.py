"""The finance agent: answers close questions and drafts variance commentary.

The model proposes; code decides. Figures come only from tools, and every answer passes the verifier
before it is released. Two modes:
- mock: deterministic and offline, so the demo, tests and evals run with no AWS account.
- bedrock: Claude on Amazon Bedrock through the Converse API with tool use.
"""

from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass, field

from . import settings
from .data import PERIOD, PRIOR_PERIOD, chunk_by_id
from .ledger import Variance, all_variances, fmt_aed, fmt_pct
from .retrieval import tokenize
from .tools import (
    Evidence,
    describe,
    tool_find_accounts,
    tool_get_variance,
    tool_list_material,
    tool_search_policies,
)
from .verifier import verify

SYSTEM_PROMPT = f"""You are a month-end close assistant for Meridian Trading FZE (synthetic demo company). The period is {PERIOD}; the prior month is {PRIOR_PERIOD}.

Rules:
- Answer only from tool results. Never compute or estimate a number yourself; copy amounts and percentages exactly as tools return them (e.g. "AED 80,000", "+43.2%").
- Cite every statement with the ids tools give you, in square brackets, e.g. [materiality#2] or [ledger:6100] or [driver:6100].
- If an account owner has not given an explanation, say the variance is awaiting an explanation. Never invent a business reason.
- If the tools do not answer the question, say so plainly.
- Be brief: at most 5 sentences or a short list."""

TOOL_SPECS = [
    {
        "toolSpec": {
            "name": "search_policies",
            "description": "Search the company's finance policies (materiality, close calendar, accruals, FX revaluation, intercompany, revenue recognition). Returns policy sections with citable ids.",
            "inputSchema": {"json": {"type": "object", "properties": {"query": {"type": "string"}}, "required": ["query"]}},
        }
    },
    {
        "toolSpec": {
            "name": "find_accounts",
            "description": "Find trial-balance accounts matching a name or code, e.g. 'rent' or '6100'.",
            "inputSchema": {"json": {"type": "object", "properties": {"query": {"type": "string"}}, "required": ["query"]}},
        }
    },
    {
        "toolSpec": {
            "name": "get_variance",
            "description": "Get an account's current balance, comparison balance, variance, materiality decision, CFO escalation flag and the owner's explanation. basis is 'prior' (vs prior month) or 'budget'.",
            "inputSchema": {
                "json": {
                    "type": "object",
                    "properties": {"account": {"type": "string"}, "basis": {"type": "string", "enum": ["prior", "budget"]}},
                    "required": ["account", "basis"],
                }
            },
        }
    },
    {
        "toolSpec": {
            "name": "list_material_variances",
            "description": "List every variance that the materiality policy requires to be explained this month.",
            "inputSchema": {"json": {"type": "object", "properties": {}}},
        }
    },
]


@dataclass
class AgentResult:
    question: str
    answer: str
    mode: str
    evidence: Evidence
    verdict: dict
    latency_ms: int
    trace: list[dict] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "question": self.question,
            "answer": self.answer,
            "mode": self.mode,
            "status": self.verdict["status"],
            "checks": self.verdict["checks"],
            "sources": [
                {"id": c.id, "document": c.doc_title, "section": c.heading, "text": c.text}
                for c in sorted(self.evidence.chunks.values(), key=lambda c: c.id)
            ],
            "ledger": [describe(v) for v in self.evidence.variances.values()],
            "tool_calls": self.evidence.calls,
            "latency_ms": self.latency_ms,
        }


# ---------------------------------------------------------------- mock mode


def _direction(v: Variance) -> str:
    return "up" if v.amount >= 0 else "down"


def _variance_sentence(v: Variance) -> str:
    against = f"the prior month ({fmt_aed(v.comparison)})" if v.basis == "prior" else f"budget ({fmt_aed(v.comparison)})"
    pct = "" if v.pct is None else f" ({fmt_pct(v.pct)})"
    verdict = "must be explained" if v.material else "is below the explanation threshold"
    cites = f"[ledger:{v.account}, {v.rule}]"
    out = f"Against {against} it is {_direction(v)} {fmt_aed(abs(v.amount))}{pct} and {verdict} {cites}."
    if v.escalate:
        out += f" It is large enough to go to the CFO [{v.rule}, materiality#4]."
    return out


def commentary(v: Variance) -> str:
    """Close-pack commentary for one material variance, built only from ledger facts and the owner's note."""
    basis = "the prior month" if v.basis == "prior" else "budget"
    pct = "" if v.pct is None else f" ({fmt_pct(v.pct)})"
    head = f"{v.name} is {_direction(v)} {fmt_aed(abs(v.amount))}{pct} against {basis} [ledger:{v.account}, {v.rule}]."
    if v.driver:
        return f"{head} {v.driver} [driver:{v.account}]"
    return f"{head} Awaiting an explanation from the account owner [materiality#6]."


def _extractive(question: str, chunk_texts: list[tuple[str, str]], max_sentences: int = 2) -> str:
    """Pick the sentences that best answer the question, favouring the best-ranked policy section."""
    q = set(tokenize(question))
    scored = []
    for rank, (cid, text) in enumerate(chunk_texts):
        for i, sent in enumerate(re.split(r"(?<=[.])\s+(?=[A-Z])", text)):
            overlap = len(q & set(tokenize(sent)))
            if overlap:
                scored.append((overlap - 0.75 * rank, -rank, -i, cid, sent))
    scored.sort(reverse=True)
    picked = [s for s in scored[:max_sentences] if s[0] > 0] or scored[:1]
    if not picked:
        return ""
    return " ".join(f"{sent} [{cid}]" for *_, cid, sent in picked)


def _mock(question: str, ev: Evidence) -> str:
    q = question.lower()
    accounts = tool_find_accounts(ev, question)

    numbers_intent = re.search(
        r"\b(variances?|why|up|down|increase[ds]?|decrease[ds]?|change[ds]?|moved?|movement|tracking|against|vs|versus|compared?|budget|balance|how much|material)\b|\b\d{4}\b",
        q,
    )
    if re.search(r"\b(which|list|show)\b.*\bvariances?\b|\bwhat variances\b", q) and not accounts:
        items = tool_list_material(ev)
        if not items:
            return "No variance meets the explanation threshold this month [materiality#2]."
        lines = [f"These variances must be explained in the {PERIOD} close pack:"]
        for d in items:
            pct = "" if d["variance_pct"] == "n/a" else f" ({d['variance_pct']})"
            basis = "prior month" if d["basis"] == "prior" else "budget"
            flag = " Escalate to the CFO." if d["escalate_to_cfo"] else ""
            lines.append(f"- {d['account']} {d['name']} vs {basis}: {d['variance_amount']}{pct} [ledger:{d['account']}, {d['deciding_rule']}].{flag}")
        return "\n".join(lines)

    if accounts and numbers_intent:
        parts = []
        for a in accounts[:2]:
            tool_get_variance(ev, a["account"], "prior")
            tool_get_variance(ev, a["account"], "budget")
            prior = ev.variances[f"{a['account']}/prior"]
            budget = ev.variances[f"{a['account']}/budget"]
            parts.append(
                f"{prior.name} ({prior.account}) was {fmt_aed(prior.current)} in {PERIOD} [ledger:{prior.account}]. "
                + _variance_sentence(prior)
                + " "
                + _variance_sentence(budget)
            )
            drivers = [v for v in (prior, budget) if v.material]
            for v in drivers:
                basis = "prior month" if v.basis == "prior" else "budget"
                if v.driver:
                    parts.append(f"Owner's explanation (vs {basis}): {v.driver} [driver:{v.account}]")
                else:
                    parts.append(f"No owner's explanation is on file for the variance vs {basis}; it is awaiting one [materiality#6].")
        return "\n\n".join(parts)

    policy_hits = tool_search_policies(ev, question)
    answer = _extractive(question, [(h["id"], h["text"]) for h in policy_hits])
    return answer or "The policies and ledger in this demo do not answer that question."


# ------------------------------------------------------------- bedrock mode


def _bedrock_client():
    import boto3

    return boto3.client("bedrock-runtime", region_name=settings.aws_region())


def _run_tool(ev: Evidence, name: str, args: dict):
    if name == "search_policies":
        return tool_search_policies(ev, args.get("query", ""))
    if name == "find_accounts":
        return tool_find_accounts(ev, args.get("query", ""))
    if name == "get_variance":
        return tool_get_variance(ev, str(args.get("account", "")), args.get("basis", "prior"))
    if name == "list_material_variances":
        return tool_list_material(ev)
    return {"error": f"unknown tool {name}"}


def _bedrock(question: str, ev: Evidence, trace: list[dict]) -> str:
    client = _bedrock_client()
    messages = [{"role": "user", "content": [{"text": question}]}]
    for _ in range(settings.max_agent_turns()):
        resp = client.converse(
            modelId=settings.bedrock_model_id(),
            system=[{"text": SYSTEM_PROMPT}],
            messages=messages,
            toolConfig={"tools": TOOL_SPECS},
            inferenceConfig={"maxTokens": 800, "temperature": 0},
        )
        msg = resp["output"]["message"]
        messages.append(msg)
        trace.append({"stop_reason": resp.get("stopReason"), "usage": resp.get("usage")})
        tool_uses = [b["toolUse"] for b in msg["content"] if "toolUse" in b]
        if not tool_uses:
            return "".join(b.get("text", "") for b in msg["content"]).strip()
        results = []
        for tu in tool_uses:
            output = _run_tool(ev, tu["name"], tu.get("input", {}))
            results.append({"toolResult": {"toolUseId": tu["toolUseId"], "content": [{"json": {"result": output}}]}})
        messages.append({"role": "user", "content": results})
    return "Stopped: the agent reached its tool-call limit without a final answer."


def _bedrock_commentary(v: Variance) -> str:
    facts = describe(v)
    prompt = (
        "Write close-pack commentary for this variance in at most two sentences. Use only these facts, copy figures exactly, "
        "and end each sentence with citations from cite_as in square brackets. If driver says no explanation is on file, "
        "say it is awaiting an explanation from the account owner.\n\n" + json.dumps(facts)
    )
    resp = _bedrock_client().converse(
        modelId=settings.bedrock_model_id(),
        system=[{"text": SYSTEM_PROMPT}],
        messages=[{"role": "user", "content": [{"text": prompt}]}],
        inferenceConfig={"maxTokens": 300, "temperature": 0},
    )
    return "".join(b.get("text", "") for b in resp["output"]["message"]["content"]).strip()


# ------------------------------------------------------------------ public


def tamper(answer: str) -> str:
    """Demo of the gate: change the first AED amount by 5,000 so the verifier must hold the answer."""
    match = re.search(r"AED (\d[\d,]*)", answer)
    if not match:
        return answer + " Total impact AED 123,456 [ledger:9999]."
    wrong = int(match.group(1).replace(",", "")) + 5000
    return answer[: match.start(1)] + f"{wrong:,}" + answer[match.end(1) :]


def ask(question: str, tamper_answer: bool = False) -> AgentResult:
    started = time.perf_counter()
    ev = Evidence()
    trace: list[dict] = []
    mode = settings.mode()
    answer = _bedrock(question, ev, trace) if mode == "bedrock" else _mock(question, ev)
    if tamper_answer:
        answer = tamper(answer)
    verdict = verify(answer, ev).to_dict()
    return AgentResult(
        question=question,
        answer=answer,
        mode=mode,
        evidence=ev,
        verdict=verdict,
        latency_ms=int((time.perf_counter() - started) * 1000),
        trace=trace,
    )


def variance_review() -> dict:
    """The working-day-4 variance review: every account, both bases, with verified commentary for material lines."""
    mode = settings.mode()
    rows = []
    for v in all_variances():
        row = describe(v)
        if v.material:
            ev = Evidence()
            ev.variances[f"{v.account}/{v.basis}"] = v
            for cid in {v.rule, "materiality#6", "materiality#4"}:
                chunk = chunk_by_id(cid)
                if chunk:
                    ev.chunks[cid] = chunk
            text = _bedrock_commentary(v) if mode == "bedrock" else commentary(v)
            row["commentary"] = text
            row["verification"] = verify(text, ev).to_dict()
        rows.append(row)
    material = [r for r in rows if r["material"]]
    return {
        "period": PERIOD,
        "mode": mode,
        "rows": rows,
        "summary": {
            "lines_tested": len(rows),
            "must_explain": len(material),
            "escalate_to_cfo": sum(1 for r in material if r["escalate_to_cfo"]),
            "awaiting_explanation": sum(1 for r in material if r["driver"].startswith("No explanation")),
            "held_by_verifier": sum(1 for r in material if r["verification"]["status"] != "verified"),
        },
    }
