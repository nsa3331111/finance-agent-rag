"""Fail-closed checks on every answer before it is released.

An answer is released only if:
1. it cites at least one source,
2. every citation points to evidence actually retrieved or computed in this run,
3. every amount and percentage it states matches a ledger figure computed in this run
   or a figure written in a policy section it retrieved,
and, when the question is known:
4. if the question names accounts, every ledger line the answer cites is one of those accounts
   (a real figure from the wrong account is still a wrong answer),
5. the question asks about a period the ledger holds (November 2026, or October 2026 as the prior month), and
6. any cause the answer gives ("due to", "because", "could be") is backed by an owner's note it cites.
Anything else is held for a human, with the reasons listed.

Checks 4 to 6 were added after a qwen2.5:7b run released twelve wrong answers whose figures were all
real: rent quoted for a cost-of-sales question, November 2026 for November 2025, guessed FX causes.
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass

from .data import PERIOD, PRIOR_PERIOD
from .ledger import facts_for
from .tools import Evidence

CITATION = re.compile(r"\[([a-z_]+#\d+|ledger:\d{4}|driver:\d{4})(?:\s*,\s*([a-z_]+#\d+|ledger:\d{4}|driver:\d{4}))*\]")
CITE_ID = re.compile(r"[a-z_]+#\d+|ledger:\d{4}|driver:\d{4}")
AMOUNT = re.compile(r"AED\s?-?\d[\d,]*(?:\.\d+)?|\b\d{1,3}(?:,\d{3})+(?:\.\d+)?\b")
PERCENT = re.compile(r"[+-]?\d+(?:\.\d+)?\s?%")
MONTHS = "january|february|march|april|may|june|july|august|september|october|november|december|jan|feb|mar|apr|jun|jul|aug|sep|sept|oct|nov|dec"
MONTH_YEAR = re.compile(rf"\b({MONTHS})\.?\s+(\d{{4}})\b", re.I)
CAUSE = re.compile(r"\b(due to|because|caused by|driven by|as a result of|could be|may have|might|likely|probably)\b", re.I)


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


def verify(answer: str, ev: Evidence, question: str | None = None) -> Verdict:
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

    if question is not None:
        checks += question_checks(question, answer)

    status = "verified" if all(c.passed for c in checks) else "held"
    return Verdict(status, checks)


def _periods() -> set[tuple[str, str]]:
    out = set()
    for label in (PERIOD, PRIOR_PERIOD):
        m = MONTH_YEAR.search(label)
        if m:
            out.add((m.group(1).lower()[:3], m.group(2)))
    return out


def question_checks(question: str, answer: str) -> list[Check]:
    """Checks that need the question: right account, a period the data holds, no unsupported cause."""
    from .tools import find_accounts  # local import: tools imports this module's callers

    out: list[Check] = []
    named = {a["account"] for a in find_accounts(question)}
    cited_ledger = set(re.findall(r"ledger:(\d{4})", answer))
    if named and cited_ledger:
        wrong = sorted(cited_ledger - named)
        out.append(Check("answers_the_named_account", not wrong,
                         "cites the account the question asks about" if not wrong else
                         f"the question asks about {', '.join(sorted(named))} but the answer cites ledger:{', ledger:'.join(wrong)}"))
    asked = {(m.group(1).lower()[:3], m.group(2)) for m in MONTH_YEAR.finditer(question)}
    missing = sorted(f"{mo.title()} {yr}" for mo, yr in asked - _periods())
    out.append(Check("period_in_ledger", not missing,
                     "the question's period is in the ledger" if not missing else
                     f"the ledger holds {PERIOD} and {PRIOR_PERIOD} only; the question asks about {', '.join(missing)}"))
    cause = CAUSE.search(answer)
    has_driver = re.search(r"driver:\d{4}", answer) is not None
    out.append(Check("cause_backed_by_owner_note", not cause or has_driver,
                     "no cause given, or the owner's note is cited" if not cause or has_driver else
                     f"gives a cause ({cause.group(0)!r}) without citing an owner's note"))
    return out
