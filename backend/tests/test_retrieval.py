import pytest

from app.retrieval import search

CASES = [
    ("materiality threshold for explaining a variance", "materiality#2"),
    ("when is the trial balance frozen", "close_calendar#4"),
    ("late utilities bill accrual", "accruals#2"),
    ("which rate is used to revalue foreign currency", "fx_revaluation#2"),
    ("intercompany difference escalation", "intercompany#2"),
    ("cut-off testing deliveries", "revenue_recognition#3"),
]


@pytest.mark.parametrize("query,expected", CASES)
def test_expected_section_in_top3(query, expected):
    assert expected in [h.chunk.id for h in search(query, 3)]
