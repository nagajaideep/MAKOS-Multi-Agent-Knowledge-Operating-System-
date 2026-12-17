"""Build an immutable, indexed event log from the publisher's original XES."""

from contextlib import closing
import hashlib
import json
from pathlib import Path
import sqlite3
import tempfile
import time
import urllib.request
import xml.etree.ElementTree as ET

from backend.config import ROOT

URL = "https://data.4tu.nl/file/35ed7122-966a-484e-a0e1-749b64e3366d/864493d1-3a58-47f6-ad6f-27f95f995828"
SHA = "af63bc687fc4152f2123b05c3af7772b37ef3fce2d3f67f812666c9e356baae7"
SIZE = 728558522
RAW = ROOT / "data/raw/BPI_Challenge_2019.xes"
ARCHIVE = RAW.with_suffix(".sqlite")
PRIMARY = "2000000007_00001"
EXCEPTION = "4507000548_00010"
REVERSAL = "4507000391_00010"


def checksum(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def download():
    RAW.parent.mkdir(parents=True, exist_ok=True)
    if RAW.exists():
        if checksum(RAW) != SHA:
            raise ValueError(
                f"Unexpected checksum for {RAW}. Preserve it and check the release."
            )
        return
    partial = RAW.with_suffix(".part")
    with partial.open("ab") as stream:
        while stream.tell() < SIZE:
            start = stream.tell()
            end = min(start + 8388608, SIZE) - 1
            request = urllib.request.Request(
                URL, headers={"Range": f"bytes={start}-{end}"}
            )
            for attempt in range(4):
                try:
                    with urllib.request.urlopen(request, timeout=90) as response:
                        if (
                            response.headers.get("Content-Range")
                            != f"bytes {start}-{end}/{SIZE}"
                        ):
                            raise ValueError("4TU returned an unexpected range")
                        block = response.read()
                        if len(block) != end - start + 1:
                            raise IOError("Short read")
                    break
                except OSError:
                    if attempt == 3:
                        raise
                    time.sleep(2**attempt)
            stream.write(block)
            print(f"4TU download {stream.tell() / SIZE:.0%}", flush=True)
    if checksum(partial) != SHA:
        partial.unlink()
        raise ValueError("4TU checksum mismatch. Retry the download.")
    partial.replace(RAW)


def fields(element):
    return {
        field.get("key"): field.get("value")
        for field in element
        if field.tag != "event"
    }


def ingest(db):
    db.executescript("""
        CREATE TABLE item(
          id TEXT PRIMARY KEY, trace INTEGER UNIQUE, category TEXT, area TEXT,
          vendor TEXT, gr_required INTEGER, gr_based INTEGER
        );
        CREATE TABLE event(
          trace INTEGER, pos INTEGER, at TEXT, activity TEXT, value TEXT,
          PRIMARY KEY(trace, pos)
        ) WITHOUT ROWID;
        CREATE TABLE manifest(body TEXT);
    """)
    parser = ET.iterparse(RAW, events=("start", "end"))
    _, root = next(parser)
    trace = 0
    for kind, node in parser:
        if kind != "end" or node.tag != "trace":
            continue
        trace += 1
        item = fields(node)
        key = item["Purchasing Document"] + "_" + item["Item"]
        if key != item["concept:name"]:
            raise ValueError(f"Inconsistent item key at trace {trace}")
        db.execute(
            "INSERT INTO item VALUES (?,?,?,?,?,?,?)",
            (
                key,
                trace,
                item["Item Category"],
                item["Sub spend area text"],
                item["Vendor"],
                item["Goods Receipt"] == "true",
                item["GR-Based Inv. Verif."] == "true",
            ),
        )
        events = []
        for pos, event in enumerate(node.findall("event"), 1):
            row = fields(event)
            events.append(
                (
                    trace,
                    pos,
                    row["time:timestamp"],
                    row["concept:name"],
                    row["Cumulative net worth (EUR)"],
                )
            )
        db.executemany("INSERT INTO event VALUES (?,?,?,?,?)", events)
        root.clear()
        if trace % 50000 == 0:
            print(f"{trace:,} items", flush=True)
    totals = db.execute("""
        SELECT count(*), count(DISTINCT substr(id,1,instr(id,'_')-1)),
               (SELECT count(*) FROM event), (SELECT count(DISTINCT activity) FROM event)
        FROM item
    """).fetchone()
    report = dict(zip(("items", "orders", "events", "activities"), totals))
    if totals[:3] != (251734, 76349, 1595923):
        raise ValueError(report)
    report.update(
        sha256=SHA,
        url=URL,
        categories=dict(
            db.execute("SELECT category,count(*) FROM item GROUP BY category")
        ),
    )
    db.execute("INSERT INTO manifest VALUES (?)", (json.dumps(report),))
    db.commit()
    if db.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
        raise ValueError("Archive integrity check failed")
    return report


def connect(path=ARCHIVE):
    db = sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA query_only=ON")
    return db


def manifest():
    with closing(connect()) as db:
        return json.loads(db.execute("SELECT body FROM manifest").fetchone()[0])


def prepare():
    if ARCHIVE.is_file() and manifest()["sha256"] == SHA:
        return manifest()
    download()
    with tempfile.TemporaryDirectory(dir=RAW.parent) as directory:
        candidate = Path(directory) / "archive.db"
        with closing(sqlite3.connect(candidate)) as db:
            report = ingest(db)
        candidate.replace(ARCHIVE)
    return report


if __name__ == "__main__":
    print(json.dumps(prepare(), indent=2))
