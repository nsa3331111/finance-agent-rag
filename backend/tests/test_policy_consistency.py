"""The thresholds the code enforces must be the ones the policy text states. If either changes alone, this fails."""

import re

from app.data import chunk_by_id, load_materiality


def _amounts(text):
    return {int(x.replace(",", "")) for x in re.findall(r"AED ([\d,]+)", text)}


def test_config_matches_policy_text():
    cfg = load_materiality()
    s2 = chunk_by_id("materiality#2").text
    assert f"{round(cfg['pct_threshold'] * 100)}%" in s2
    assert cfg["abs_threshold"] in _amounts(s2)
    assert cfg["revenue_abs_threshold"] in _amounts(chunk_by_id("materiality#3").text)
    assert cfg["escalation_threshold"] in _amounts(chunk_by_id("materiality#4").text)
    assert cfg["abs_threshold"] in _amounts(chunk_by_id("materiality#5").text)


def test_every_cited_rule_exists():
    for cid in load_materiality()["sources"].values():
        assert chunk_by_id(cid) is not None
