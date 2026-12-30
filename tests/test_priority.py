import pytest

from app.priority import priority_reason


@pytest.mark.parametrize("quote", [
    "Her condition is worse than last time", "બાળક દૂધ પીતું નથી",
    "હાલત પહેલાં કરતાં ખરાબ છે", "बच्चा दूध नहीं पी रहा",
    "She is struggling to breathe", "The baby is not feeding",
])
def test_explicit_signal(quote):
    assert priority_reason(quote)


@pytest.mark.parametrize("quote", [
    "No difficulty breathing", "Not getting worse", "हालत पहले से खराब नहीं है",
    "શ્વાસ લેવામાં તકલીફ નથી", "Visit overdue", "BP 118/78",
])
def test_no_automatic_priority(quote):
    assert priority_reason(quote) is None


def test_semantic_signal():
    assert priority_reason("Please get someone here right away", "urgent_help") == "Urgent help requested"
