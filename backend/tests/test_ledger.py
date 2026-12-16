import pytest

from app.ledger import all_variances, variance_for


def test_rent_vs_prior_is_material():
    v = variance_for("6100", "prior")
    assert v.amount == 80000
    assert round(v.pct * 100, 1) == 43.2
    assert v.material and not v.escalate
    assert v.rule == "materiality#2"


def test_revenue_rule_applies_below_ten_percent():
    v = variance_for("4000", "budget")
    assert v.amount == 220000 and round(v.pct * 100, 1) == 4.8
    assert v.material and v.rule == "materiality#3"


def test_escalation_at_500k():
    v = variance_for("4000", "prior")
    assert v.amount == 510000 and v.escalate


def test_large_percentage_but_small_amount_is_not_material():
    v = variance_for("6400", "budget")  # +60% but only AED 36,000
    assert round(v.pct * 100) == 60 and v.amount == 36000
    assert not v.material


def test_large_amount_but_small_percentage_is_not_material():
    v = variance_for("1100", "prior")  # AED 540,000 but +9.2%
    assert v.amount == 540000 and not v.material and not v.escalate


def test_sign_flip_skips_percentage_test():
    v = variance_for("7100", "prior")  # -12,000 -> 58,000
    assert v.pct is None and v.rule == "materiality#5" and v.material


def test_zero_budget_skips_percentage_test():
    v = variance_for("7100", "budget")
    assert v.pct is None and v.material


def test_unknown_basis_rejected():
    with pytest.raises(ValueError):
        variance_for("6100", "forecast")


def test_review_counts():
    material = [v for v in all_variances() if v.material]
    assert len(all_variances()) == 28
    assert len(material) == 9
