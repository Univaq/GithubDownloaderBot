#!/usr/bin/env python3
"""Benchmark the production SQLiteJobRepository against a real initialized schema.

Example:
    python scripts/benchmark_sqlite_queue.py --jobs 50000 --enqueues 100 --claims 500 --claim-workers 4
"""
from __future__ import annotations

import argparse
import asyncio
import json
import math
import statistics
import tempfile
import time
from pathlib import Path
import sys
from types import SimpleNamespace

import aiosqlite

# The legacy bootstrap package is intentionally not installed as a wheel;
# benchmark it from the checked-out repository root, as the bot entrypoint does.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import repositories.database_connection as database_connection
from github_bot.infrastructure.database.sqlite_job_repository import SQLiteJobRepository
from repositories.database import initialize_database


CLAIM_SQL = """
SELECT queued.*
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


def summarize(values: list[float], wall_clock_seconds: float) -> dict[str, object]:
    return {
        "operations": len(values),
        "wall_clock_seconds": round(wall_clock_seconds, 4),
        "ops_per_second": round(len(values) / wall_clock_seconds, 2)
        if wall_clock_seconds else 0,
        "latency_ms": {
            "median": round(statistics.median(values), 3),
            "p95": round(percentile(values, 0.95), 3),
            "p99": round(percentile(values, 0.99), 3),
            "max": round(max(values), 3),
        },
    }


async def run(args: argparse.Namespace) -> None:
    with tempfile.TemporaryDirectory(prefix="ghbot-sqlite-bench-") as directory:
        database = Path(directory) / "benchmark.db"
        # Use the same schema/migrations and WAL setup as the bot bootstrap.
        database_connection.settings = SimpleNamespace(database_path=database)
        await initialize_database()
        repository = SQLiteJobRepository(database)

        async with aiosqlite.connect(database) as db:
            await db.executemany(
                """INSERT INTO selections
                   (id, user_id, chat_id, download_url, file_name, job_type)
                   VALUES (?, ?, ?, ?, ?, 'source')""",
                (
                    (f"selection-{i}", 1000 + i, 1000 + i,
                     f"https://example.test/{i}.zip", f"{i}.zip")
                    for i in range(args.enqueues)
                ),
            )
            await db.commit()

        enqueue_latencies: list[float] = []
        enqueue_started = time.perf_counter()
        for i in range(args.enqueues):
            started = time.perf_counter()
            result = await repository.enqueue_selection(
                f"selection-{i}", 1000 + i, None, None,
                max_queue_size=100, max_active_per_user=5,
            )
            if not result.accepted:
                raise RuntimeError(f"Production repository rejected enqueue: {result}")
            enqueue_latencies.append((time.perf_counter() - started) * 1000)
        enqueue_elapsed = time.perf_counter() - enqueue_started

        # Large backlog is separate from the bounded enqueue phase.
        async with aiosqlite.connect(database) as db:
            await db.executemany(
                """INSERT INTO jobs (user_id, chat_id, repo_url, status)
                   VALUES (?, ?, ?, 'queued')""",
                (
                    (job_id % 1000, job_id % 1000,
                     f"https://example.test/backlog-{job_id}.zip")
                    for job_id in range(args.jobs)
                ),
            )
            await db.commit()
            await db.execute("ANALYZE")
            cursor = await db.execute("EXPLAIN QUERY PLAN " + CLAIM_SQL)
            plan = [
                {"id": row[0], "parent": row[1], "detail": row[3]}
                for row in await cursor.fetchall()
            ]

        claim_latencies: list[float] = []
        claimed_ids: list[int] = []
        claim_errors: list[str] = []

        async def claim_batch(count: int) -> None:
            for _ in range(count):
                started = time.perf_counter()
                try:
                    job = await repository.claim_next()
                    elapsed = (time.perf_counter() - started) * 1000
                    if job is None:
                        raise RuntimeError("Production repository returned no queued job")
                    claim_latencies.append(elapsed)
                    claimed_ids.append(job.id)
                except Exception as exc:
                    claim_errors.append(repr(exc))
                    return

        counts = [args.claims // args.claim_workers] * args.claim_workers
        for index in range(args.claims % args.claim_workers):
            counts[index] += 1
        claim_started = time.perf_counter()
        await asyncio.gather(*(claim_batch(count) for count in counts))
        claim_elapsed = time.perf_counter() - claim_started

        async with aiosqlite.connect(database) as db:
            cursor = await db.execute(
                "SELECT COUNT(*) FROM jobs WHERE status = 'queued'"
            )
            remaining_queued = int((await cursor.fetchone())[0])

        uses_user_status = any("idx_jobs_user_status" in item["detail"] for item in plan)
        uses_queue_index = any(
            index_name in item["detail"]
            for item in plan
            for index_name in ("idx_jobs_status_id", "idx_jobs_user_status")
        )
        report = {
            "repository": "SQLiteJobRepository (production implementation)",
            "schema": "initialize_database() production schema and migrations",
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
            raise SystemExit("Production repository benchmark did not complete unique claims")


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
    asyncio.run(run(args))


if __name__ == "__main__":
    main()
