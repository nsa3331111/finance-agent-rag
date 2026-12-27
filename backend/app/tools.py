"""Tools the agent can call. Each call records what it returned as evidence for the verifier."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

import functools

from . import retrieval, tracing
from .data import Chunk, account_by_code, chunk_by_id, load_accounts
from .ledger import Variance, all_variances, fmt_aed, fmt_pct, variance_for

ALIASES = {
    "4000": ["product revenue", "product sales", "sales", "revenue"],
    "4100": ["service revenue", "services"],
    "5000": ["cogs", "cost of goods sold", "cost of sales"],
    "6000": ["salaries", "wages", "payroll", "staff costs"],
    "6100": ["rent", "lease", "warehouse"],
    "6200": ["utilities", "electricity", "dewa"],
    "6300": ["marketing", "advertising"],
    "6400": ["professional fees", "consultants", "audit fees", "legal"],
    "6500": ["travel"],
    "7000": ["finance costs", "interest"],
    "7100": ["fx", "foreign exchange", "revaluation", "currency"],
    "1100": ["receivables", "debtors", "ar"],
    "2100": ["intercompany", "meridian logistics"],
    "2200": ["accrued expenses", "accruals"],
}


@dataclass
class Evidence:
    chunks: dict[str, Chunk] = field(default_factory=dict)
    variances: dict[str, Variance] = field(default_factory=dict)  # key "code/basis"
    calls: list[dict] = field(default_factory=list)

    def citable_ids(self) -> set[str]:
        ids = set(self.chunks)
        for v in self.variances.values():
            ids.add(f"ledger:{v.account}")
            if v.driver:
                ids.add(f"driver:{v.account}")
        return ids


def _traced(name: str):
    """Each tool call becomes a span in the request's trace (see app/tracing.py)."""

    def wrap(fn):
        @functools.wraps(fn)
        def inner(*args, **kwargs):
            with tracing.span(f"tool.{name}") as sp:
                out = fn(*args, **kwargs)
                if sp is not None:
                    sp.attributes["results"] = len(out) if isinstance(out, list) else (0 if "error" in out else 1)
                return out

        return inner

    return wrap


def find_accounts(query: str) -> list[dict]:
    q = query.lower()
    hits = []
    for acct in load_accounts():
        names = [acct.name.lower(), *ALIASES.get(acct.code, [])]
        if re.search(rf"\b{acct.code}\b", q) or any(re.search(rf"\b{re.escape(n)}\b", q) for n in names):
            hits.append({"account": acct.code, "name": acct.name, "category": acct.category})
    # "revenue" alone should not pull in service revenue when product revenue is named, and vice versa
    if len(hits) > 1 and any(h["account"] == "4100" for h in hits) and "service" not in q:
        hits = [h for h in hits if h["account"] != "4100"]
    return hits


@_traced("search_policies")
def tool_search_policies(ev: Evidence, query: str, k: int = 3) -> list[dict]:
    hits = retrieval.search(query, k)
    for h in hits:
        ev.chunks[h.chunk.id] = h.chunk
    out = [{"id": h.chunk.id, "document": h.chunk.doc_title, "section": h.chunk.heading, "text": h.chunk.text} for h in hits]
    ev.calls.append({"tool": "search_policies", "input": {"query": query}, "output_ids": [o["id"] for o in out]})
    return out


@_traced("get_variance")
def tool_get_variance(ev: Evidence, account: str, basis: str) -> dict:
    if account_by_code(account) is None:
        return {"error": f"unknown account {account}"}
    v = variance_for(account, basis)
    _record(ev, v)
    ev.calls.append({"tool": "get_variance", "input": {"account": account, "basis": basis}})
    return describe(v)


@_traced("list_material_variances")
def tool_list_material(ev: Evidence) -> list[dict]:
    out = []
    for v in all_variances():
        if v.material:
            _record(ev, v)
            out.append(describe(v))
    ev.calls.append({"tool": "list_material_variances", "input": {}})
    return out


def _record(ev: Evidence, v: Variance) -> None:
    """A variance result carries the policy section that decided it, so that section becomes citable."""
    ev.variances[f"{v.account}/{v.basis}"] = v
    rule = chunk_by_id(v.rule)
    if rule:
        ev.chunks[rule.id] = rule
    extra = ([] if v.driver else ["materiality#6"]) + (["materiality#4"] if v.escalate else [])
    for cid in extra:
        chunk = chunk_by_id(cid)
        if chunk:
            ev.chunks[chunk.id] = chunk


@_traced("find_accounts")
def tool_find_accounts(ev: Evidence, query: str) -> list[dict]:
    hits = find_accounts(query)
    ev.calls.append({"tool": "find_accounts", "input": {"query": query}, "output": [h["account"] for h in hits]})
    return hits


def describe(v: Variance) -> dict:
    """The exact strings the model is told to copy, so numbers in answers match the ledger."""
    return {
        "account": v.account,
        "name": v.name,
        "basis": v.basis,
        "current_period_amount": fmt_aed(v.current),
        "comparison_amount": fmt_aed(v.comparison),
        "variance_amount": fmt_aed(v.amount),
        "variance_pct": fmt_pct(v.pct),
        "material": v.material,
        "escalate_to_cfo": v.escalate,
        "deciding_rule": v.rule,
        "driver": v.driver or "No explanation on file from the account owner.",
        "cite_as": [f"ledger:{v.account}", v.rule] + ([f"driver:{v.account}"] if v.driver else ["materiality#6"])
        + (["materiality#4"] if v.escalate else []),
    }
