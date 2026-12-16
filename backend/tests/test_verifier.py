"""Each gate must be able to fail. These tests break an answer on purpose and expect it to be held."""

from app.agent import ask
from app.tools import Evidence, tool_get_variance, tool_search_policies
from app.verifier import verify


def _evidence():
    ev = Evidence()
    tool_get_variance(ev, "6100", "prior")
    tool_search_policies(ev, "materiality threshold")
    return ev


GOOD = "Rent and lease is up AED 80,000 (+43.2%) against the prior month [ledger:6100, materiality#2]."


def test_good_answer_is_released():
    assert verify(GOOD, _evidence()).status == "verified"


def test_wrong_amount_is_held():
    v = verify(GOOD.replace("80,000", "85,000"), _evidence())
    assert v.status == "held"
    assert "AED 85,000" in [c for c in v.checks if c.name == "figures_match_ledger"][0].detail


def test_wrong_percentage_is_held():
    assert verify(GOOD.replace("43.2%", "45.0%"), _evidence()).status == "held"


def test_citation_to_unretrieved_source_is_held():
    assert verify(GOOD.replace("materiality#2", "fx_revaluation#2"), _evidence()).status == "held"


def test_answer_without_citations_is_held():
    assert verify("Rent and lease is up AED 80,000 against the prior month.", _evidence()).status == "held"


def test_number_from_policy_text_is_allowed():
    ev = _evidence()
    assert verify("Variances of at least AED 50,000 and 10% must be explained [materiality#2].", ev).status == "verified"


def test_every_mock_answer_is_verified():
    for q in [
        "Why is rent up this month?",
        "Which variances must be explained this month?",
        "How is marketing tracking against budget?",
        "When is the trial balance frozen?",
        "Why did FX revaluation move?",
    ]:
        assert ask(q).verdict["status"] == "verified", q
