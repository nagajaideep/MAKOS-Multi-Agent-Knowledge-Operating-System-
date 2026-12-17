"""Source invariants for the exact 4TU release. Run python -m backend.procurement.archive first."""

from contextlib import closing
import sqlite3

import pytest
from backend.procurement import archive


def test_release():
    data = archive.manifest()
    assert (data["items"], data["orders"], data["events"]) == (251734, 76349, 1595923)
    assert sum(data["categories"].values()) == data["items"]
    assert data["sha256"] == archive.SHA


def test_original_event_positions():
    with closing(archive.connect()) as db:
        rows = db.execute("""
            SELECT id, pos, activity, at FROM item JOIN event USING(trace)
            WHERE (trace=11 AND pos>=10) OR (trace=1252 AND pos>=8)
            ORDER BY trace,pos
        """)
        assert [tuple(row) for row in rows] == [
            (archive.PRIMARY, 10, "Record Invoice Receipt", "2018-01-17T08:11:00.000Z"),
            (archive.PRIMARY, 11, "Record Goods Receipt", "2018-02-21T12:53:00.000Z"),
            (archive.PRIMARY, 12, "Remove Payment Block", "2018-02-21T12:55:00.000Z"),
            (archive.PRIMARY, 13, "Clear Invoice", "2018-03-08T12:22:00.000Z"),
            (archive.EXCEPTION, 8, "Clear Invoice", "2018-04-05T13:49:00.000Z"),
            (
                archive.EXCEPTION,
                9,
                "Cancel Invoice Receipt",
                "2018-07-23T00:08:00.000Z",
            ),
        ]
        with pytest.raises(sqlite3.OperationalError):
            db.execute("DELETE FROM event WHERE trace=11")


def test_historical_cutoff():
    from backend.procurement.source import read_item

    item = read_item(archive.PRIMARY, 10)
    assert len(item["events"]) == 10
    assert all(event["at"] < "2018-02" for event in item["events"])
    with pytest.raises(ValueError):
        read_item(archive.PRIMARY, 14)
