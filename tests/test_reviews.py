import sqlite3
from contextlib import closing
import pytest
from backend.procurement.archive import EXCEPTION, REVERSAL
from backend.procurement.workspace import Workspace
from backend.procurement.reviews import propose, decide


def review(ws, key=EXCEPTION):
    revision = ws.ask("analyst-1", key, "Review invoice")["revision"]
    return propose(ws, "analyst-1", key, revision)


def test_readback_and_restart(tmp_path):
    ws = Workspace(tmp_path)
    op = review(ws)
    with pytest.raises(PermissionError):
        decide(ws, "analyst-1", op, "approve")
    assert decide(ws, "supervisor", op, "approve", lose_ack=True) == "FIN-00001"
    assert decide(Workspace(tmp_path), "supervisor", op, "approve") == "FIN-00001"
    with closing(sqlite3.connect(tmp_path / "finance.sqlite")) as db:
        assert db.execute("SELECT count(*) FROM tickets").fetchone()[0] == 1
    assert (tmp_path / "proof" / op / "04-verified.png").is_file()


def test_reject_and_stale(tmp_path):
    ws = Workspace(tmp_path)
    op = review(ws)
    decide(ws, "supervisor", op, "reject")
    with pytest.raises(ValueError):
        decide(ws, "supervisor", op, "approve")
    op = review(ws, REVERSAL)
    ws.advance("analyst-1", REVERSAL, 1, 4)
    with pytest.raises(ValueError):
        decide(ws, "supervisor", op, "approve")
    assert not (tmp_path / "finance.sqlite").exists()


def test_interrupted_after_write(tmp_path, monkeypatch):
    from backend.procurement import reviews

    ws = Workspace(tmp_path)
    op = review(ws)
    actual = reviews.file_review

    def interrupt(*args, **kwargs):
        actual(*args, **kwargs)
        raise InterruptedError()

    monkeypatch.setattr(reviews, "file_review", interrupt)
    assert decide(ws, "supervisor", op, "approve") is None
    assert ws.view(EXCEPTION)["proposal"]["status"] == "uncertain"
    monkeypatch.setattr(reviews, "file_review", actual)
    assert decide(Workspace(tmp_path), "supervisor", op, "verify") == "FIN-00001"
