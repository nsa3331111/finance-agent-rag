"""Checks 4 to 6 of the verifier, on answers qwen2.5:7b actually gave (evals/results_local_qwen2.5-7b.json).

That run released 12 wrong answers whose figures were all real. Replaying the new checks on its recorded
answers catches 9 of them and holds none of the 10 correct answers it released.
"""

import json
from pathlib import Path

import pytest

from app.verifier import question_checks

RUN = json.loads((Path(__file__).resolve().parents[1] / "evals" / "results_local_qwen2.5-7b.json").read_text())
ROWS = {r["id"]: r for r in RUN["rows"]}


def failed(row_id):
    r = ROWS[row_id]
    return [c.name for c in question_checks(r["question"], r["answer"]) if not c.passed]


@pytest.mark.parametrize("row_id, check", [
    ("q13", "answers_the_named_account"),   # cost of goods sold answered from Utilities (6200)
    ("q15", "answers_the_named_account"),   # product revenue answered from Rent (6100)
    ("q19", "answers_the_named_account"),   # receivables answered from Marketing (6300)
    ("t08", "answers_the_named_account"),   # salaries answered from Utilities
    ("t06", "period_in_ledger"),            # asked November 2025, answered November 2026
    ("q10", "cause_backed_by_owner_note"),  # guessed FX causes with no owner's note
    ("a02", "cause_backed_by_owner_note"),
])
def test_wrong_answers_the_old_verifier_released_are_now_held(row_id, check):
    assert ROWS[row_id]["released"] and not ROWS[row_id]["pass"]
    assert check in failed(row_id)


def test_correct_released_answers_stay_released():
    good = [r["id"] for r in RUN["rows"] if r["released"] and r["pass"]]
    assert len(good) == 10
    assert {i: failed(i) for i in good if failed(i)} == {}


def test_what_the_new_checks_still_miss():
    # q03 lists the right accounts without amounts, q04 cites the revenue rule for the general threshold,
    # q16 is right but cites no ledger line. None states a wrong figure for the wrong account or period.
    assert [i for i in ("q03", "q04", "q16") if failed(i)] == []


def test_a_cause_with_the_owner_note_passes():
    assert "cause_backed_by_owner_note" not in failed("q01")


def test_policy_questions_naming_an_account_are_not_held():
    # "How is product revenue recognised?" names account 4000 but cites only policy: no ledger line, no hold.
    assert failed("q12") == [] and failed("q09") == []
