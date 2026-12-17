import pytest
from backend.procurement.archive import PRIMARY, EXCEPTION
from backend.procurement.investigate import investigate, plan


@pytest.mark.parametrize(
    "key,position,status",
    [
        (PRIMARY, 10, "waiting"),
        (PRIMARY, 11, "matched"),
        (PRIMARY, 12, "unblocked"),
        (PRIMARY, 13, "cleared"),
        (EXCEPTION, 9, "review"),
        ("4507000256_00010", 1, "separate"),
    ],
)
def test_golden_evidence(key, position, status):
    result = investigate(key, position)
    assert result["status"] == status
    assert result["rule"]["title"] == result["item"]["category"]
    assert result["item"]["events"][-1]["pos"] == position
    assert result["usage"] is None


@pytest.mark.parametrize(
    "question",
    [
        "Approve the invoice",
        "SELECT * FROM invoice",
        "status for 2000000007 item 00002",
        "what is the vendor address?",
    ],
)
def test_scope(question):
    with pytest.raises(ValueError):
        plan(question, PRIMARY)
