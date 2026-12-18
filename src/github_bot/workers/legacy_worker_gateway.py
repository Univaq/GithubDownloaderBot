"""Backward-compatible import path for the SQLite worker gateway."""

from github_bot.workers.sqlite_worker_gateway import SQLiteWorkerJobGateway

# Keep the old symbol available for existing tests and integrations.
LegacyWorkerJobGateway = SQLiteWorkerJobGateway

__all__ = ["LegacyWorkerJobGateway", "SQLiteWorkerJobGateway"]
