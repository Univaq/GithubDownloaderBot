# Worker migration plan

## Current ownership

The production composition root (`bot.py`) always injects `SQLiteWorkerJobGateway(SQLiteJobRepository(...))` into the download worker. There is no runtime feature flag and no production fallback to the legacy job-claim/status functions.

- `SQLiteJobRepository` is the sole production owner for atomic claims and terminal state transitions.
- `SQLiteWorkerJobGateway` adapts domain jobs to the dictionary payload consumed by `process_download_job()`.
- The legacy persistence facade remains for compatibility with existing handlers, queue-size reads, and migration tests; its old claim/finish/fail functions are not used by the production worker.

## Non-negotiable cutover invariants

1. **Exactly one claim owner.** A job must be claimed once. Do not call legacy `claim_next_job()` and new `SQLiteJobRepository.claim_next()` for the same worker iteration.
2. **One state-transition owner.** After a job is claimed, use one repository family for completion/failure.
3. **Compare-and-set transitions.** Completion requires the current state to be `delivering`; failure requires the current state to be either `running` (download/preparation failure) or `delivering` (delivery failure). Stale workers must not overwrite a newer state.
4. **Payload compatibility.** Preserve `id`, `user_id`, `chat_id`, `repo_url`, `job_type`, `file_name`, `status`, `error`, `queue_message_id`, and `queue_chat_id`.
5. **Side effects stay intact.** Keep progress updates, Telegram document upload, user failure notification, queue-message cleanup, and temporary-file cleanup unchanged during the first persistence cutover.
6. **Single active poller.** Do not run two bot instances against the same Telegram bot token during rollout; Telegram long polling can conflict.

## Verification and rollout

1. Run the full test suite and lint/compile checks before deployment.
2. Use a staging/manual smoke test to verify queue claiming, successful completion, processing failures, Telegram notifications, and restart behavior.
3. Deploy one bot polling instance and monitor worker logs closely. No environment flag is needed to select the persistence backend.

## Rollback

If the SQLite worker path fails verification, roll back the deployment commit and restart a single bot instance. Do not run two worker paths concurrently, and do not change the database schema as part of this cutover.

## Current readiness

The production composition root now selects the SQLite gateway unconditionally. This repository change does not deploy to the VPS; no live deployment or VPS change has been performed.
