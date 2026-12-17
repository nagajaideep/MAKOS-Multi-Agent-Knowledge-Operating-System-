"""Reproduce the procurement benchmark with fresh state and the pinned archive."""

import argparse
import csv
import json
import math
import platform
import sqlite3
import tempfile
import time
from collections import Counter
from contextlib import closing
from itertools import groupby
from pathlib import Path

import httpx

from backend.agents import retrieval

from . import archive
from .investigate import INDEX, MODEL, evaluate, investigate
from .workspace import Workspace

QUESTIONS = [
    "What is holding up this invoice?",
    "Are we waiting for receiving?",
    "Has the invoice cleared?",
    "Is the invoice still pending?",
    "Show the goods receipt status.",
    "Check the invoice for PO 2000000007 item 00001.",
    "Has the payment block been removed?",
    "What changed for this purchase?",
    "Is there a receipt on file?",
    "Show this item's invoice timeline.",
]
# Manually mapped to the four numbered process descriptions, independent of ranking.
QUERIES = [
    (1, "invoice after GR"),
    (1, "goods receipt based verification"),
    (1, "invoice follows receipt"),
    (2, "invoice before GR"),
    (2, "batch process removes block"),
    (2, "can an invoice arrive before goods receipt"),
    (3, "two way match"),
    (3, "partial invoices"),
    (3, "order value without separate goods receipt"),
    (4, "consignment"),
    (4, "invoice handled separately"),
    (4, "absence of invoice against the item"),
]


def percentiles(values):
    ordered = sorted(values)
    return {
        f"p{p}": round(ordered[math.ceil(len(ordered) * p / 100) - 1], 3)
        for p in (50, 95)
    }


def workload(directory, sharing, port, repeats):
    ws = Workspace(directory, port, sharing)
    records = []
    timings = []
    for iteration in range(repeats):
        run = ws.new_run()
        start = time.perf_counter()
        for pos, expected in [(10, "waiting"), (11, "matched")]:
            if pos == 11:
                ws.advance("replay", archive.PRIMARY, run, 10)
            for user, question in enumerate(QUESTIONS, 1):
                reply = ws.ask(f"analyst-{user}", archive.PRIMARY, question)
                result = reply["result"]
                if result["status"] != expected or len(result["item"]["events"]) != pos:
                    raise RuntimeError("Wrong answer or historical cutoff")
                if port and not result["usage"]:
                    raise RuntimeError("Incomplete usage records")
        timings.append(1000 * (time.perf_counter() - start))
        for row in reversed(ws.view(archive.PRIMARY)["ledger"]):
            if row["kind"] != "release":
                records.append(dict(row, sharing=sharing, iteration=iteration + 1))
    summary = {
        name: sum(r[name] for r in records)
        for name in ("reads", "searches", "calls", "input", "output", "failures")
    }
    summary.update(
        requests=20 * repeats,
        refreshes=sum(r["kind"] == "refresh" for r in records),
        reused=sum(r["kind"] == "reuse" for r in records),
        batch_ms=percentiles(timings),
        request_ms=percentiles(
            [r["elapsed"] for r in records if r["kind"] != "refresh"]
        ),
    )
    return summary, records


def compare(root, port, repeats):
    report = {}
    rows = []
    with tempfile.TemporaryDirectory() as tmp:
        for sharing, name in [(False, "independent"), (True, "shared")]:
            report[name], results = workload(Path(tmp) / name, sharing, port, repeats)
            rows.extend(results)
    with (root / ("model.csv" if port else "rules.csv")).open(
        "w", newline="", encoding="utf8"
    ) as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    return report


def corpus_check():
    # Cross-check against an independently expressed temporal predicate over the raw log.
    with closing(archive.connect()) as db:
        reference = {
            row[0]
            for row in db.execute("""
          SELECT trace FROM event WHERE activity IN ('Clear Invoice','Cancel Invoice Receipt')
          GROUP BY trace HAVING min(CASE WHEN activity='Clear Invoice' THEN pos END)
                              < max(CASE WHEN activity='Cancel Invoice Receipt' THEN pos END)
        """)
        }
        predicted = set()
        routes = Counter()
        rows = db.execute("""SELECT e.trace,e.activity,e.value,i.category,i.gr_required,i.gr_based
                           FROM event e JOIN item i ON i.trace=e.trace ORDER BY e.trace,e.pos""")
        for trace, group in groupby(rows, lambda r: r[0]):
            events = list(group)
            item = dict(events[0], events=events)
            code, title, _ = evaluate(item)
            routes[code] += 1
            if title == "Cancellation after clearance":
                predicted.add(trace)
        if sum(routes.values()) != 251734 or predicted != reference:
            raise RuntimeError("Event reconciliation failed")
        return {
            "statuses": routes,
            "items": sum(routes.values()),
            "cancellation_after_clearance": len(reference),
            "extra": len(predicted - reference),
            "missed": len(reference - predicted),
        }


def ranking():
    rows = []
    for expected, query in QUERIES:
        order = [i + 1 for i in retrieval.rank(query, INDEX)]
        rows.append(
            {
                "query": query,
                "section": expected,
                "rank": order.index(expected) + 1 if expected in order else None,
            }
        )
    return {
        "recall_at_1": sum(r["rank"] == 1 for r in rows) / len(rows),
        "mrr": sum(1 / r["rank"] for r in rows if r["rank"]) / len(rows),
        "queries": rows,
    }


def cross_check(port):
    samples = []
    with closing(archive.connect()) as db:
        rows = db.execute("""WITH ranked AS (SELECT id,trace,category,row_number() OVER
          (PARTITION BY category ORDER BY trace) AS n FROM item)
          SELECT id,category,(SELECT max(pos) FROM event WHERE trace=r.trace)
          FROM ranked r WHERE n IN (1,101,301,501,701) ORDER BY category,n""")
        for key, category, pos in rows:
            result = investigate(key, pos, port)
            if not result["usage"]:
                raise RuntimeError("Local model unavailable")
            samples.append(dict(result["usage"], key=key, category=category))
    return {
        "correct": sum(s["agrees"] for s in samples),
        "n": len(samples),
        "observations": samples,
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, help="Optional loopback Ollama port")
    parser.add_argument("--out", type=Path, default=Path("data/runtime/evaluation"))
    args = parser.parse_args()
    args.out.mkdir(exist_ok=True, parents=True)
    report = {
        "source": archive.manifest(),
        "python": platform.python_version(),
        "sqlite": sqlite3.sqlite_version,
        "system": platform.system(),
        "architecture": platform.machine(),
        "retrieval": ranking(),
    }
    report["corpus"] = corpus_check()
    report["rules"] = compare(args.out, None, 30)
    if args.port:
        url = f"http://127.0.0.1:{args.port}/api"
        report["model_digest"] = next(
            m["digest"]
            for m in httpx.get(url + "/tags", trust_env=False).json()["models"]
            if m["name"] == MODEL
        )
        report["ollama"] = httpx.get(url + "/version", trust_env=False).json()[
            "version"
        ]
        report["model_check"] = cross_check(args.port)
        report["model"] = compare(args.out, args.port, 1)
    (args.out / "results.json").write_text(
        json.dumps(report, indent=2) + "\n", encoding="utf8"
    )
    print(
        json.dumps(
            {k: v for k, v in report.items() if k in ("rules", "model", "corpus")},
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
