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
