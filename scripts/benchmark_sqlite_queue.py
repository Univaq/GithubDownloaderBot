#!/usr/bin/env python3
"""Reproducible SQLite queue micro-benchmark (no network or bot token required).

Example:
    python scripts/benchmark_sqlite_queue.py --jobs 10000 --claims 500
"""
from __future__ import annotations

import argparse
import json
import math
import sqlite3
import statistics
import tempfile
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


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--jobs", type=int, default=10_000)
    parser.add_argument("--claims", type=int, default=500)
    args = parser.parse_args()
    if args.jobs < 1 or args.claims < 1 or args.claims > args.jobs:
        parser.error("jobs and claims must be positive, and claims cannot exceed jobs")

    with tempfile.TemporaryDirectory(prefix="ghbot-sqlite-bench-") as directory:
        database = Path(directory) / "benchmark.db"
        db = sqlite3.connect(database, timeout=30.0)
        db.execute("PRAGMA journal_mode=WAL")
        db.execute("PRAGMA synchronous=NORMAL")
        db.execute("PRAGMA busy_timeout=30000")
        db.execute(
            """CREATE TABLE jobs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                status TEXT NOT NULL,
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                error TEXT
            )"""
        )
        db.execute("CREATE INDEX idx_jobs_status_id ON jobs(status, id)")
        db.execute("CREATE INDEX idx_jobs_terminal_updated ON jobs(status, updated_at)")
        db.execute("CREATE INDEX idx_jobs_user_status ON jobs(user_id, status)")
        db.executemany(
            "INSERT INTO jobs(user_id, status) VALUES (?, 'queued')",
            ((job_id % 1000,) for job_id in range(args.jobs)),
        )
        db.commit()
        db.execute("ANALYZE")

        plan = [
            {"id": row[0], "parent": row[1], "detail": row[3]}
            for row in db.execute("EXPLAIN QUERY PLAN " + CLAIM_SQL)
        ]

        latencies_ms: list[float] = []
        started = time.perf_counter()
        for _ in range(args.claims):
            operation_started = time.perf_counter()
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(CLAIM_SQL).fetchone()
            if row is None:
                db.rollback()
                raise RuntimeError("Queue unexpectedly became empty during benchmark")
            updated = db.execute(
                "UPDATE jobs SET status='running', updated_at=CURRENT_TIMESTAMP "
                "WHERE id=? AND status='queued'",
                (row[0],),
            )
            if updated.rowcount != 1:
                db.rollback()
                raise RuntimeError("Claim compare-and-set unexpectedly failed")
            db.commit()
            latencies_ms.append((time.perf_counter() - operation_started) * 1000)

        elapsed = time.perf_counter() - started
        report = {
            "database": "SQLite WAL, synchronous=NORMAL",
            "queued_jobs_seeded": args.jobs,
            "successful_claims": len(latencies_ms),
            "elapsed_seconds": round(elapsed, 4),
            "claims_per_second": round(len(latencies_ms) / elapsed, 2),
            "claim_latency_ms": {
                "median": round(statistics.median(latencies_ms), 3),
                "p95": round(percentile(latencies_ms, 0.95), 3),
                "max": round(max(latencies_ms), 3),
            },
            "query_plan": plan,
            "uses_status_id_index": any(
                "idx_jobs_status_id" in item["detail"] for item in plan
            ),
            "uses_user_status_index": any(
                "idx_jobs_user_status" in item["detail"] for item in plan
            ),
            "uses_queue_index": any(
                index_name in item["detail"]
                for item in plan
                for index_name in ("idx_jobs_status_id", "idx_jobs_user_status")
            ),
        }
        print(json.dumps(report, indent=2))
        # SQLite may choose either index to scan queued rows depending on table
        # statistics and data distribution. Both are valid queue indexes; the
        # correlated active-job lookup must still use the user/status index.
        if not report["uses_queue_index"] or not report["uses_user_status_index"]:
            raise SystemExit("Expected queue and active-job indexes were not selected")
        db.close()


if __name__ == "__main__":
    main()
