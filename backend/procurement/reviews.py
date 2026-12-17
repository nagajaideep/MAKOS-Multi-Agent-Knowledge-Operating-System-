"""Bind review approval to one current revision and verify through the inbox UI."""

import hashlib
import json
from .tickets import file_review
from .workspace import log


def digest(run, key, revision, summary):
    return hashlib.sha256(
        json.dumps([run, key, revision, summary]).encode()
    ).hexdigest()


def propose(ws, actor, key, revision):
    if not actor.startswith("analyst-"):
        raise PermissionError("An analyst must request review.")
    with ws.transaction(True) as (db, run):
        current = ws.current(db, run, key, ws.position(db, run, key))
        if not current or current["id"] != revision:
            raise ValueError("Review the current evidence before filing.")
        result = json.loads(current["body"])
        if result["status"] != "review":
            raise ValueError("This revision has no review exception.")
        item = result["item"]
        summary = (
            f"Investigate {key}. {result['answer']} Source: BPI 2019, trace {item['trace']}, "
            f"events 1–{item['events'][-1]['pos']}, process section {result['rule']['section']}."
        )
        operation = digest(run, key, revision, summary)
        inserted = db.execute(
            """INSERT INTO proposals(run,item,revision,operation,summary,requester,status)
                 VALUES(?,?,?,?,?,?,'pending') ON CONFLICT(revision) DO NOTHING""",
            (run, key, revision, operation, summary, actor),
        )
        if inserted.rowcount:
            log(db, run, key, actor, "proposed", revision, summary)
        return operation


def decide(ws, actor, operation, action, *, lose_ack=False):
    if actor != "supervisor":
        raise PermissionError("Supervisor credentials required.")
    with ws.transaction(True) as (db, run):
        row = db.execute(
            "SELECT * FROM proposals WHERE run=? AND operation=?", (run, operation)
        ).fetchone()
        if not row or actor == row["requester"]:
            raise ValueError("No independent approval is available.")
        key, revision, summary = row["item"], row["revision"], row["summary"]
        if row["status"] == "verified":
            return row["ticket"]
        current = ws.current(db, run, key, ws.position(db, run, key))
        if (
            not current
            or current["id"] != revision
            or operation != digest(run, key, revision, summary)
        ):
            raise ValueError("Proposal expired. Inspect the current evidence.")
        recovery = action == "verify" and row["status"] in ("filing", "uncertain")
        if not recovery and (
            action not in ("approve", "reject") or row["status"] != "pending"
        ):
            raise ValueError("This proposal has already been decided.")
        status = "rejected" if action == "reject" else "filing"
        db.execute(
            "UPDATE proposals SET approver=?,status=? WHERE operation=?",
            (actor, status, operation),
        )
        log(db, run, key, actor, action, revision, operation)
        if status == "rejected":
            return None
    # Commit the dispatch intent before opening a browser. Recovery is lookup only.
    try:
        ticket = file_review(
            ws.directory, operation, summary, lose_ack=lose_ack, lookup_only=recovery
        )
        status, error = "verified", None
    except Exception as exc:
        ticket, status, error = (
            None,
            "uncertain",
            f"{type(exc).__name__}: verify the inbox before taking further action.",
        )
    with ws.transaction(True) as (db, _):
        db.execute(
            """UPDATE proposals SET status=?,ticket=?,error=? WHERE operation=? AND status!='verified'""",
            (status, ticket, error, operation),
        )
        log(db, run, key, "browser", status, revision, ticket or error)
    return ticket
