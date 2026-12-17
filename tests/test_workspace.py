from concurrent.futures import ThreadPoolExecutor
from backend.procurement.workspace import Workspace
from backend.procurement.archive import PRIMARY, EXCEPTION


def test_concurrent_miss_restart_and_isolation(tmp_path):
    ws = Workspace(tmp_path)
    with ThreadPoolExecutor(10) as pool:
        replies = list(
            pool.map(
                lambda i: ws.ask(f"analyst-{i}", PRIMARY, "Invoice status?"), range(10)
            )
        )
    assert len({r["revision"] for r in replies}) == 1
    assert sum(r["reuse"] for r in replies) == 9
    assert Workspace(tmp_path).ask("analyst", PRIMARY, "Waiting for receiving?")[
        "reuse"
    ]
    assert not ws.ask("analyst", EXCEPTION, "Invoice status?")["reuse"]
    assert ws.view(PRIMARY)["totals"]["reads"] == 2
    assert not Workspace(tmp_path / "other").ask("analyst", PRIMARY, "Invoice status?")[
        "reuse"
    ]
    ws.new_run()
    assert not ws.view(PRIMARY)["history"]


def test_baseline(tmp_path):
    ws = Workspace(tmp_path, sharing=False)
    for i in range(3):
        assert not ws.ask(str(i), PRIMARY, "Invoice status")["reuse"]
    assert ws.view(PRIMARY)["totals"]["reads"] == 3


def test_refresh_only_watched_item_and_keep_history(tmp_path):
    import pytest

    ws = Workspace(tmp_path)
    first = ws.ask("a", PRIMARY, "What is holding up this invoice?")
    other = ws.ask("a", EXCEPTION, "Why was this cancelled?")
    run = ws.view(PRIMARY)["run"]
    ws.advance("a", PRIMARY, run, 10)
    with pytest.raises(ValueError):
        ws.advance("a", PRIMARY, run, 10)
    state = ws.view(PRIMARY)
    assert state["result"]["status"] == "matched"
    assert state["totals"]["reads"] == 3 and state["totals"]["searches"] == 2
    assert ws.view(PRIMARY, first["revision"])["result"]["status"] == "waiting"
    assert ws.view(EXCEPTION)["revision"] == other["revision"]
    assert ws.ask("b", PRIMARY, "Is it cleared?")["reuse"]
    ws.advance("a", PRIMARY, run, 11)
    ws.advance("a", PRIMARY, run, 12)
    with pytest.raises(ValueError):
        ws.advance("a", PRIMARY, run, 13)
    assert ws.view(PRIMARY)["position"] == 13
    assert ws.view(PRIMARY)["result"]["status"] == "cleared"


def test_cancellation_and_late_replacement(tmp_path):
    from backend.procurement.archive import REVERSAL

    ws = Workspace(tmp_path)
    ws.ask("a", REVERSAL, "Receipt status")
    run = ws.view(REVERSAL)["run"]
    for pos, name in [(4, "Cancel Goods Receipt"), (5, "Record Goods Receipt")]:
        ws.advance("a", REVERSAL, run, pos)
        assert ws.view(REVERSAL)["result"]["item"]["events"][-1]["activity"] == name
