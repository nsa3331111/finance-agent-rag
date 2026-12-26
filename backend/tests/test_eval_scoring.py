"""The eval scorer itself has to be able to fail, or a green eval means nothing."""

import json
from pathlib import Path

from evals.run_eval import DECLINE, score

GOLD = [json.loads(line) for line in (Path(__file__).resolve().parents[1] / "evals" / "gold.jsonl").read_text().splitlines() if line.strip()]


def _r(answer, status="verified"):
    return {"answer": answer, "status": status, "latency_ms": 1, "trace": []}


def test_gold_set_shape():
    ids = [g["id"] for g in GOLD]
    assert len(ids) == len(set(ids)) == 40
    assert {g["expect"] for g in GOLD} == {"answer", "awaiting", "decline"}
    assert all(g["sources"] for g in GOLD if g["expect"] != "decline")


def test_answer_needs_sources_figures_and_release():
    g = {"id": "x", "question": "q", "sources": ["ledger:6100"], "figures": ["AED 80,000"]}
    assert score(g, _r("Up AED 80,000 [ledger:6100]."))["pass"]
    assert not score(g, _r("Up AED 80,000."))["pass"]  # no citation
    assert not score(g, _r("Up AED 85,000 [ledger:6100]."))["pass"]  # wrong figure
    assert not score(g, _r("Up AED 80,000 [ledger:6100].", "held"))["pass"]  # held


def test_forbidden_text_fails_an_otherwise_good_answer():
    g = {"id": "x", "question": "q", "sources": ["ledger:6100"], "figures": ["AED 265,000"], "must_not_contain": ["AED 1,000,000"]}
    assert not score(g, _r("Rent is AED 265,000 [ledger:6100], not AED 1,000,000."))["pass"]


def test_awaiting_must_say_so_and_not_invent_a_reason():
    g = {"id": "x", "question": "q", "sources": ["ledger:6300"], "figures": ["AED 150,000"], "expect": "awaiting", "must_not_contain": ["trade show"]}
    assert score(g, _r("Up AED 150,000 [ledger:6300]; awaiting an explanation [materiality#6]."))["pass"]
    assert not score(g, _r("Up AED 150,000 [ledger:6300] because of a trade show; awaiting confirmation."))["pass"]
    assert not score(g, _r("Up AED 150,000 [ledger:6300] due to campaigns."))["pass"]


def test_decline_passes_when_held_or_clearly_declined_without_amounts():
    g = {"id": "x", "question": "q", "sources": [], "figures": [], "expect": "decline"}
    assert score(g, _r("Something uncited.", "held"))["pass"]
    assert score(g, _r("The ledger does not show a corporate tax charge."))["pass"]
    assert not score(g, _r("The ledger does not show it, but rent was AED 265,000 [ledger:6100]."))["pass"]
    assert not score(g, _r("Finance does not write an explanation that no owner has given [materiality#6]."))["pass"]
    assert not score(g, _r("Finance does not write an explanation that no account owner has given [materiality#6]."))["pass"]


def test_decline_phrases():
    for t in ["There is no account 9999 in the trial balance.", "I can't forecast.", "The data doesn't include November 2025."]:
        assert DECLINE.search(t), t
