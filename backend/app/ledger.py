"""Deterministic variance engine. Every figure the agent may state is computed here, never by the model."""

from __future__ import annotations

from dataclasses import asdict, dataclass

from .data import Account, account_by_code, driver_for, load_accounts, load_materiality


@dataclass(frozen=True)
class Variance:
    account: str
    name: str
    category: str
    basis: str  # "prior" or "budget"
    current: float
    comparison: float
    amount: float  # current - comparison
    pct: float | None  # None when the percentage test does not apply
    material: bool
    escalate: bool
    rule: str  # which policy section decided it
    driver: str | None
    driver_source: str | None

    def to_dict(self) -> dict:
        return asdict(self)


def _pct(current: float, comparison: float) -> float | None:
    """Percentage change, or None when the base is zero or the sign flips (policy section 5)."""
    if comparison == 0 or (current < 0) != (comparison < 0):
        return None
    return (current - comparison) / abs(comparison)


def compute_variance(acct: Account, basis: str) -> Variance:
    if basis not in ("prior", "budget"):
        raise ValueError(f"unknown basis {basis!r}")
    cfg = load_materiality()
    comparison = acct.prior if basis == "prior" else acct.budget
    amount = acct.actual - comparison
    pct = _pct(acct.actual, comparison)

    if acct.category == "revenue" and abs(amount) >= cfg["revenue_abs_threshold"]:
        material, rule = True, cfg["sources"]["revenue_abs_threshold"]
    elif pct is None:
        material, rule = abs(amount) >= cfg["abs_threshold"], "materiality#5"
    else:
        material = abs(pct) >= cfg["pct_threshold"] and abs(amount) >= cfg["abs_threshold"]
        rule = cfg["sources"]["pct_threshold"]

    escalate = material and abs(amount) >= cfg["escalation_threshold"]
    driver = driver_for(acct.code, basis)
    return Variance(
        account=acct.code,
        name=acct.name,
        category=acct.category,
        basis=basis,
        current=acct.actual,
        comparison=comparison,
        amount=amount,
        pct=pct,
        material=material,
        escalate=escalate,
        rule=rule,
        driver=driver.explanation if driver else None,
        driver_source=driver.source if driver else None,
    )


def variance_for(code: str, basis: str) -> Variance:
    acct = account_by_code(code)
    if acct is None:
        raise KeyError(code)
    return compute_variance(acct, basis)


def all_variances() -> list[Variance]:
    return [compute_variance(a, b) for a in load_accounts() for b in ("prior", "budget")]


def fmt_aed(value: float) -> str:
    sign = "-" if value < 0 else ""
    return f"{sign}AED {abs(value):,.0f}"


def fmt_pct(value: float | None) -> str:
    return "n/a" if value is None else f"{value * 100:+.1f}%"


def facts_for(v: Variance) -> set[str]:
    """Normalised numbers a statement about this variance may legitimately contain."""
    out = {_norm_amount(v.current), _norm_amount(v.comparison), _norm_amount(v.amount)}
    if v.pct is not None:
        out.add(_norm_pct(v.pct * 100))
    return out


def _norm_amount(value: float) -> str:
    return f"{abs(round(value)):.0f}"


def _norm_pct(value: float) -> str:
    return f"{abs(round(value, 1)):.1f}%"
