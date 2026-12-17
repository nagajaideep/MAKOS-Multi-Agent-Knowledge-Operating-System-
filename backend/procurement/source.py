"""The timeline reader sees only a released prefix of a single purchase item."""

from contextlib import closing
from . import archive


def read_item(key, through):
    if through < 1:
        raise ValueError("Choose an event position starting at 1.")
    with closing(archive.connect()) as db:
        rows = db.execute(
            """
            SELECT item.*, pos, at, activity, value FROM item JOIN event USING(trace)
            WHERE id=? AND pos<=? ORDER BY pos
        """,
            (key, through),
        ).fetchall()
    if not rows or rows[-1]["pos"] != through:
        raise ValueError("No such purchase item or event position.")
    item = dict(rows[0])
    columns = ("pos", "at", "activity", "value")
    for name in columns:
        del item[name]
    item["events"] = [{name: row[name] for name in columns} for row in rows]
    return item
