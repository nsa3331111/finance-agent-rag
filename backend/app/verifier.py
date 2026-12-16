"""Fail-closed checks on every answer before it is released.

An answer is released only if:
1. it cites at least one source,
2. every citation points to evidence actually retrieved or computed in this run, and
3. every amount and percentage it states matches a ledger figure computed in this run
   or a figure written in a policy section it retrieved.
Anything else is held for a human, with the reasons listed.
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass

from .ledger import facts_for
from .tools import Evidence

CITATION = re.compile(r"\[([a-z_]+#\d+|ledger:\d{4}|driver:\d{4})(?:\s*,\s*([a-z_]+#\d+|ledger:\d{4}|driver:\d{4}))*\]")
CITE_ID = re.compile(r"[a-z_]+#\d+|ledger:\d{4}|driver:\d{4}")
AMOUNT = re.compile(r"AED\s?-?\d[\d,]*(?:\.\d+)?|\b\d{1,3}(?:,\d{3})+(?:\.\d+)?\b")
PERCENT = re.compile(r"[+-]?\d+(?:\.\d+)?\s?%")


@dataclass
class Check:
    name: str
    passed: bool
    detail: str


@dataclass
class Verdict:
    status: str  # "verified" or "held"
    checks: list[Check]

    def to_dict(self) -> dict:
        return {"status": self.status, "checks": [asdict(c) for c in self.checks]}


def _norm_amount(token: str) -> str:
    digits = re.sub(r"[^\d.]", "", token)
    return f"{abs(round(float(digits))):.0f}" if digits else token


def _norm_pct(token: str) -> str:
    return f"{abs(round(float(re.sub(r'[^\d.]', '', token)), 1)):.1f}%"


def allowed_numbers(ev: Evidence) -> set[str]:
    allowed: set[str] = set()
    for v in ev.variances.values():
        allowed |= facts_for(v)
    for chunk in ev.chunks.values():
        allowed |= {_norm_amount(t) for t in AMOUNT.findall(chunk.text)}
        allowed |= {_norm_pct(t) for t in PERCENT.findall(chunk.text)}
    return allowed


def verify(answer: str, ev: Evidence) -> Verdict:
    checks: list[Check] = []

    cited = set(CITE_ID.findall(" ".join(m.group(0) for m in CITATION.finditer(answer))))
    checks.append(Check("cites_sources", bool(cited), f"{len(cited)} citation(s) found" if cited else "the answer cites no source"))

    unknown = sorted(cited - ev.citable_ids())
    checks.append(
        Check(
            "citations_exist",
            not unknown,
            "every citation points to evidence from this run" if not unknown else f"cites evidence not retrieved in this run: {', '.join(unknown)}",
        )
    )

    allowed = allowed_numbers(ev)
    stated = [(t, _norm_amount(t)) for t in AMOUNT.findall(answer)] + [(t, _norm_pct(t)) for t in PERCENT.findall(answer)]
    bad = [t for t, n in stated if n not in allowed]
    checks.append(
        Check(
            "figures_match_ledger",
            not bad,
            f"all {len(stated)} figure(s) re-derived from the ledger or the cited policy" if not bad else f"figure(s) not found in the ledger or retrieved policy: {', '.join(bad)}",
        )
    )

    status = "verified" if all(c.passed for c in checks) else "held"
    return Verdict(status, checks)
