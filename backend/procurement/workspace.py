"""Transactional shared investigations. One local workspace per access group."""

from contextlib import closing, contextmanager
from datetime import datetime, timezone
import json
import sqlite3
import time
from . import archive
from .investigate import VERSION, investigate, plan

SCHEMA = """
CREATE TABLE IF NOT EXISTS runs(id INTEGER PRIMARY KEY, started TEXT);
CREATE TABLE IF NOT EXISTS cursor(
    run INTEGER, item TEXT, pos INTEGER, PRIMARY KEY(run,item)
);
CREATE TABLE IF NOT EXISTS answers(
    id INTEGER PRIMARY KEY, run INTEGER, item TEXT, pos INTEGER, version TEXT, body TEXT
);
CREATE INDEX IF NOT EXISTS lookup ON answers(run,item,pos,version,id);
CREATE TABLE IF NOT EXISTS ledger(
    id INTEGER PRIMARY KEY, run INTEGER, item TEXT, at TEXT, actor TEXT, kind TEXT,
    revision INTEGER, question TEXT, elapsed REAL, reads INTEGER, searches INTEGER,
    calls INTEGER, input INTEGER, output INTEGER, failures INTEGER
);
CREATE TABLE IF NOT EXISTS proposals(
    id INTEGER PRIMARY KEY, run INTEGER, item TEXT, revision INTEGER UNIQUE,
    operation TEXT UNIQUE, summary TEXT, requester TEXT, status TEXT,
    approver TEXT, ticket TEXT, error TEXT
);
"""


def now():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def log(
    db,
    run,
    key,
    actor,
    kind,
    revision=None,
    question="",
    start=None,
    reads=0,
    searches=0,
    result=None,
):
    elapsed = (time.perf_counter() - start) * 1000 if start else 0
    usage = (result or {}).get("usage") or {}
    error = int(bool((result or {}).get("model_error")))
    db.execute(
        """INSERT INTO ledger(run,item,at,actor,kind,revision,question,elapsed,reads,searches,calls,input,output,failures)
             VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (
            run,
            key,
            now(),
            actor,
            kind,
            revision,
            question,
            elapsed,
            reads,
            searches,
            int(bool(usage)) + error,
            usage.get("input", 0),
            usage.get("output", 0),
            error,
        ),
    )


def totals(db, run):
    return dict(
        db.execute(
            """
       SELECT count(CASE WHEN kind IN ('compute','reuse') THEN 1 END) questions,
         count(CASE WHEN kind='reuse' THEN 1 END) reused,
         count(CASE WHEN kind='refresh' THEN 1 END) refreshed,
         total(reads) reads,total(searches) searches,total(calls) calls,
         total(input) input,total(output) output,total(failures) failures
       FROM ledger WHERE run=?""",
            (run,),
        ).fetchone()
    )


class Workspace:
    def __init__(self, directory, port=None, sharing=True):
        directory.mkdir(parents=True, exist_ok=True)
        self.directory = directory
        self.path = directory / "workspace.sqlite"
        self.port = port
        self.sharing = sharing
        self.version = VERSION + ("-ollama" if port else "-rules")
        with closing(sqlite3.connect(self.path)) as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.executescript(SCHEMA)
            db.execute(
                "INSERT INTO runs(started) SELECT ? WHERE NOT EXISTS (SELECT 1 FROM runs)",
                (now(),),
            )
            db.commit()

    @contextmanager
    def transaction(self, write=False):
        with closing(sqlite3.connect(self.path, timeout=65)) as db:
            db.row_factory = sqlite3.Row
            with db:
                # Reserve the writer before checking the cache to coalesce simultaneous misses.
                db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
                run = db.execute("SELECT max(id) FROM runs").fetchone()[0]
                yield db, run

    def new_run(self):
        with self.transaction(True) as (db, run):
            if db.execute(
                "SELECT 1 FROM proposals WHERE run=? AND status IN ('filing','uncertain')",
                (run,),
            ).fetchone():
                raise ValueError(
                    "Complete ticket verification before starting another replay."
                )
            return db.execute("INSERT INTO runs(started) VALUES(?)", (now(),)).lastrowid

    @staticmethod
    def position(db, run, key):
        row = db.execute(
            "SELECT pos FROM cursor WHERE run=? AND item=?", (run, key)
        ).fetchone()
        if row:
            return row[0]
        return {archive.PRIMARY: 10, archive.EXCEPTION: 9, archive.REVERSAL: 4}.get(
            key, 1
        )

    def current(self, db, run, key, pos):
        return db.execute(
            """SELECT id,body FROM answers WHERE run=? AND item=? AND pos=? AND version=?
                             ORDER BY id DESC LIMIT 1""",
            (run, key, pos, self.version),
        ).fetchone()

    def compute(self, db, run, key, pos, actor, kind, start, question="", clause=None):
        result = investigate(key, pos, self.port, clause)
        revision = db.execute(
            "INSERT INTO answers(run,item,pos,version,body) VALUES(?,?,?,?,?)",
            (run, key, pos, self.version, json.dumps(result)),
        ).lastrowid
        log(
            db,
            run,
            key,
            actor,
            kind,
            revision,
            question,
            start,
            1,
            int(clause is None),
            result,
        )
        return revision, result

    def ask(self, actor, key, question, expected_run=None):
        start = time.perf_counter()
        plan(question, key)
        with self.transaction(True) as (db, run):
            if expected_run is not None and expected_run != run:
                raise ValueError("A new replay started. Reload the item.")
            pos = self.position(db, run, key)
            hit = self.current(db, run, key, pos) if self.sharing else None
            if hit:
                revision, body = hit
                result = json.loads(body)
                log(db, run, key, actor, "reuse", revision, question, start)
            else:
                revision, result = self.compute(
                    db, run, key, pos, actor, "compute", start, question
                )
            return {"revision": revision, "reuse": bool(hit), "result": result}

    def view(self, key, revision=None):
        with self.transaction() as (db, run):
            pos = self.position(db, run, key)
            latest = self.current(db, run, key, pos)
            row = latest
            if revision is not None:
                row = db.execute(
                    "SELECT id,body FROM answers WHERE id=? AND run=? AND item=?",
                    (revision, run, key),
                ).fetchone()
                if not row:
                    raise ValueError("Revision unavailable in this replay.")
            history = [
                r[0]
                for r in db.execute(
                    "SELECT id FROM answers WHERE run=? AND item=? ORDER BY id DESC LIMIT 50",
                    (run, key),
                )
            ]
            events = [
                dict(r)
                for r in db.execute(
                    "SELECT * FROM ledger WHERE run=? AND item=? ORDER BY id DESC LIMIT 100",
                    (run, key),
                )
            ]
            proposal = (
                db.execute(
                    "SELECT * FROM proposals WHERE revision=?", (row[0],)
                ).fetchone()
                if row
                else None
            )
            return {
                "run": run,
                "key": key,
                "position": pos,
                "latest": latest[0] if latest else None,
                "revision": row[0] if row else None,
                "result": json.loads(row[1]) if row else None,
                "history": history,
                "ledger": events,
                "totals": totals(db, run),
                "proposal": dict(proposal) if proposal else None,
            }

    def advance(self, actor, key, expected_run, expected_pos, through=None):
        """Release the next genuine event, or a batch, and refresh watched evidence atomically."""
        start = time.perf_counter()
        with self.transaction(True) as (db, run):
            pos = self.position(db, run, key)
            if (expected_run, expected_pos) != (run, pos):
                raise ValueError("The replay already moved. Check the latest revision.")
            if db.execute(
                "SELECT 1 FROM proposals WHERE run=? AND item=? AND status='filing'",
                (run, key),
            ).fetchone():
                raise ValueError("Wait for the ticket read-back before advancing.")
            target = pos + 1 if through is None else through
            if target <= pos:
                raise ValueError("A replay can only move forward.")
            current = self.current(db, run, key, pos)
            if not current or not self.sharing:
                # The replay controller can check positions, but never exposes unreleased content.
                with closing(archive.connect()) as original:
                    if not original.execute(
                        "SELECT 1 FROM item JOIN event USING(trace) WHERE id=? AND pos=?",
                        (key, target),
                    ).fetchone():
                        raise ValueError("No further event at this position.")
            db.execute(
                "INSERT OR REPLACE INTO cursor VALUES(?,?,?)", (run, key, target)
            )
            log(
                db,
                run,
                key,
                actor,
                "release",
                question=f"Released positions {pos + 1}–{target}",
            )
            db.execute(
                "UPDATE proposals SET status='stale' WHERE run=? AND item=? AND status='pending'",
                (run, key),
            )
            if current and self.sharing:
                clause = json.loads(current["body"])["rule"]
                self.compute(
                    db, run, key, target, "source", "refresh", start, clause=clause
                )
            return target
