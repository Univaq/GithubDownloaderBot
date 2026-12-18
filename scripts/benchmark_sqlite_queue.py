#!/usr/bin/env python3
"""Reproducible SQLite queue benchmark (no network or bot token required).

Example:
    python scripts/benchmark_sqlite_queue.py --jobs 50000 --enqueues 1000 --claims 500
"""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import math
import sqlite3
import statistics
import tempfile
import threading
import time
from pathlib import Path


CLAIM_SQL = """
SELECT queued.id
FROM jobs AS queued
WHERE queued.status = 'queued'
ORDER BY (
    SELECT COUNT(*)
    FROM jobs AS active
    WHERE active.user_id = queued.user_id
      AND active.status IN ('running', 'delivering')
), queued.id
LIMIT 1
"""


def percentile(values: list[float], fraction: float) -> float:
    ordered = sorted(values)
    index = min(len(ordered) - 1, max(0, math.ceil(len(ordered) * fraction) - 1))
    return ordered[index]


def summarize(values: list[float], wall_clock_seconds: float) -> dict[str, float]:
    return {
        "operations": len(values),
        "wall_clock_seconds": round(wall_clock_seconds, 4),
        "ops_per_second": round(len(values) / wall_clock_seconds, 2)
        if wall_clock_seconds
        else 0,
        "sum_operation_latency_seconds": round(sum(values) / 1000, 4),
        "latency_ms": {
            "median": round(statistics.median(values), 3),
            "p95": round(percentile(values, 0.95), 3),
            "p99": round(percentile(values, 0.99), 3),
            "max": round(max(values), 3),
        },
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--jobs", type=int, default=50_000)
    parser.add_argument("--enqueues", type=int, default=100)
    parser.add_argument("--claims", type=int, default=500)
    parser.add_argument("--claim-workers", type=int, default=4)
    args = parser.parse_args()
    if min(args.jobs, args.enqueues, args.claims, args.claim_workers) < 1:
        parser.error("all benchmark counts must be positive")
    if args.enqueues > 100:
        parser.error("enqueues cannot exceed the production global queue limit (100)")
    if args.claims > args.jobs + args.enqueues:
        parser.error("claims cannot exceed seeded jobs plus enqueues")

    with tempfile.TemporaryDirectory(prefix="ghbot-sqlite-bench-") as directory:
        database = Path(directory) / "benchmark.db"
        db = sqlite3.connect(database, timeout=30.0)
        db.execute("PRAGMA journal_mode=WAL")
        db.execute("PRAGMA synchronous=NORMAL")
        db.execute("PRAGMA busy_timeout=30000")
        db.executescript(
            """
            CREATE TABLE jobs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                chat_id INTEGER NOT NULL DEFAULT 0,
                repo_url TEXT NOT NULL DEFAULT '',
                job_type TEXT NOT NULL DEFAULT 'source',
                file_name TEXT,
                queue_message_id INTEGER,
                queue_chat_id INTEGER,
                status TEXT NOT NULL,
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                error TEXT
            );
            CREATE TABLE selections (
                id TEXT PRIMARY KEY,
                user_id INTEGER NOT NULL,
                chat_id INTEGER NOT NULL,
                download_url TEXT NOT NULL,
                job_type TEXT NOT NULL,
                file_name TEXT
            );
            CREATE INDEX idx_jobs_status_id ON jobs(status, id);
            CREATE INDEX idx_jobs_terminal_updated ON jobs(status, updated_at);
            CREATE INDEX idx_jobs_user_status ON jobs(user_id, status);
            """
        )
        db.executemany(
            """INSERT INTO selections
               (id, user_id, chat_id, download_url, job_type, file_name)
               VALUES (?, ?, ?, ?, 'source', NULL)""",
            (
                (f"selection-{i}", 1000 + i, 1000 + i, f"https://example.test/{i}.zip")
                for i in range(args.enqueues)
            ),
        )
        db.commit()
        db.execute("ANALYZE")

        plan = [
            {"id": row[0], "parent": row[1], "detail": row[3]}
            for row in db.execute("EXPLAIN QUERY PLAN " + CLAIM_SQL)
        ]

        enqueue_latencies: list[float] = []
        enqueue_started = time.perf_counter()
        for i in range(args.enqueues):
            started = time.perf_counter()
            db.execute("BEGIN IMMEDIATE")
            selection = db.execute(
                "SELECT * FROM selections WHERE id = ?", (f"selection-{i}",)
            ).fetchone()
            if selection is None:
                db.rollback()
                raise RuntimeError("Benchmark selection unexpectedly missing")
            queued = db.execute(
                "SELECT COUNT(*) FROM jobs WHERE status = 'queued'"
            ).fetchone()[0]
            active = db.execute(
                """SELECT COUNT(*) FROM jobs
                   WHERE user_id = ? AND status IN ('queued', 'running', 'delivering')""",
                (selection[1],),
            ).fetchone()[0]
            if queued >= 100 or active >= 5:
                db.rollback()
                raise RuntimeError("Benchmark enqueue unexpectedly hit a queue limit")
            db.execute(
                """INSERT INTO jobs
                   (user_id, chat_id, repo_url, job_type, file_name,
                    queue_message_id, queue_chat_id, status)
                   VALUES (?, ?, ?, ?, ?, ?, ?, 'queued')""",
                (selection[1], selection[2], selection[3], selection[4], selection[5], None, None),
            )
            db.execute("DELETE FROM selections WHERE id = ?", (f"selection-{i}",))
            db.commit()
            enqueue_latencies.append((time.perf_counter() - started) * 1000)
        enqueue_elapsed = time.perf_counter() - enqueue_started

        # Seed the large backlog only after the enqueue phase: production
        # rejects new work once the global queued-job limit (100) is reached.
        db.executemany(
            "INSERT INTO jobs(user_id, status) VALUES (?, 'queued')",
            ((job_id % 1000, ) for job_id in range(args.jobs)),
        )
        db.commit()
        db.execute("ANALYZE")

        plan = [
            {"id": row[0], "parent": row[1], "detail": row[3]}
            for row in db.execute("EXPLAIN QUERY PLAN " + CLAIM_SQL)
        ]
        db.close()

        latencies_lock = threading.Lock()
        claim_latencies: list[float] = []
        claim_errors: list[str] = []
        claimed_ids: list[int] = []
        next_claim = 0
        claim_counter_lock = threading.Lock()

        def claim_batch() -> None:
            nonlocal next_claim
            connection = sqlite3.connect(database, timeout=30.0)
            connection.execute("PRAGMA busy_timeout=30000")
            while True:
                with claim_counter_lock:
                    if next_claim >= args.claims:
                        break
                    next_claim += 1
                started = time.perf_counter()
                try:
                    connection.execute("BEGIN IMMEDIATE")
                    row = connection.execute(CLAIM_SQL).fetchone()
                    if row is None:
                        connection.rollback()
                        raise RuntimeError("Queue unexpectedly empty during concurrent claims")
                    updated = connection.execute(
                        """UPDATE jobs SET status='running', updated_at=CURRENT_TIMESTAMP
                           WHERE id=? AND status='queued'""",
                        (row[0],),
                    )
                    if updated.rowcount != 1:
                        connection.rollback()
                        raise RuntimeError("Claim compare-and-set unexpectedly failed")
                    connection.commit()
                    latency = (time.perf_counter() - started) * 1000
                    with latencies_lock:
                        claim_latencies.append(latency)
                        claimed_ids.append(int(row[0]))
                except Exception as exc:
                    connection.rollback()
                    with latencies_lock:
                        claim_errors.append(str(exc))
                    break
            connection.close()

        claim_started = time.perf_counter()
        with ThreadPoolExecutor(max_workers=args.claim_workers) as pool:
            futures = [pool.submit(claim_batch) for _ in range(args.claim_workers)]
            for future in futures:
                future.result()
        claim_elapsed = time.perf_counter() - claim_started

        final_db = sqlite3.connect(database, timeout=30.0)
        remaining_queued = final_db.execute(
            "SELECT COUNT(*) FROM jobs WHERE status='queued'"
        ).fetchone()[0]
        final_db.close()

        uses_user_status = any("idx_jobs_user_status" in item["detail"] for item in plan)
        uses_queue_index = any(
            index_name in item["detail"]
            for item in plan
            for index_name in ("idx_jobs_status_id", "idx_jobs_user_status")
        )
        report = {
            "database": "SQLite WAL, synchronous=NORMAL",
            "seeded_jobs": args.jobs,
            "enqueue": summarize(enqueue_latencies, enqueue_elapsed),
            "concurrent_claim": {
                **summarize(claim_latencies, claim_elapsed),
                "workers": args.claim_workers,
                "errors": claim_errors,
            },
            "remaining_queued_jobs": remaining_queued,
            "unique_claimed_job_ids": len(set(claimed_ids)),
            "query_plan": plan,
            "uses_queue_index": uses_queue_index,
            "uses_user_status_index": uses_user_status,
        }
        print(json.dumps(report, indent=2))
        if not uses_queue_index or not uses_user_status:
            raise SystemExit("Expected queue and active-job indexes were not selected")
        if (
            claim_errors
            or len(claim_latencies) != args.claims
            or len(set(claimed_ids)) != args.claims
        ):
            raise SystemExit("Concurrent claim benchmark did not complete unique claims")


if __name__ == "__main__":
    main()
