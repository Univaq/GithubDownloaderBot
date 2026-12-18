# GitHub Downloader Bot

A Telegram bot for searching GitHub repositories and downloading repository source code and release assets.

## Requirements

- **Python 3.12 (recommended)**. Use the same version as CI to maximize availability of prebuilt Windows wheels for native dependencies such as `aiohttp` and `pydantic-core`.
- A Telegram bot token
- Optional: a GitHub personal access token for authenticated GitHub API requests

## Local setup (Windows PowerShell)

Check that the Python 3.12 launcher is installed:

```powershell
py -3.12 --version
```

Create a clean virtual environment and install dependencies:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install --prefer-binary -e ".[test]"
```

If PowerShell blocks activation, you can skip activation and run:

```powershell
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install --prefer-binary -e ".[test]"
```

If you already created `.venv` with a different Python version, remove that environment first and recreate it with `py -3.12 -m venv .venv`. Do not install into an environment created by another Python version.

## Linux/macOS setup

1. Create and activate a Python 3.12 virtual environment.
2. Install the project and test dependencies:

   ```bash
   python -m pip install --upgrade pip
   python -m pip install --prefer-binary -e '.[test]'
   ```

3. Create a `.env` file in the project root:

   ```dotenv
   BOT_TOKEN=your_telegram_bot_token
   GITHUB_TOKEN=
   USE_LOCAL_BOT_API=false
   LOCAL_BOT_API_URL=http://127.0.0.1:8081
   MAX_CONCURRENT_JOBS=1
   MAX_QUEUE_SIZE=100
   MAX_DOWNLOAD_MB=49
   ```

   Keep real tokens out of Git. Do not commit `.env`.

4. Start the bot:

   ```bash
   python bot.py
   ```

Do not run two polling instances with the same Telegram bot token at the same time. Set `MAX_CONCURRENT_JOBS` between 1 and 8; the default is 1. Download and upload streams use bounded 64 KiB chunks, while the worker limit bounds the number of simultaneous network transfers and progress tasks.

## Abuse and download safety

The download queue accepts at most 100 queued jobs globally and at most 5 queued, running, or delivering jobs per Telegram user. The per-user check is performed in the same SQLite write transaction as enqueueing, so concurrent callbacks cannot bypass the limit. Download URLs must use HTTPS and an explicitly allowed GitHub asset host; every redirect destination is validated before it is requested. User-controlled and GitHub-provided filenames are reduced to a safe basename, stripped of control characters, and limited to 128 characters before being sent to Telegram. Failure logs and persisted job errors omit raw exception messages to avoid leaking signed download URLs or query tokens.

The SQLite worker repository claims jobs inside `BEGIN IMMEDIATE` transactions and changes status only when the expected previous status matches, preventing concurrent workers from claiming the same queued row. A job moves from `queued` to `running` while it downloads and prepares the file, then commits `delivering` immediately before the Telegram document request. On startup, `running` jobs are safely returned to `queued`; `delivering` jobs are marked failed with an explicit "delivery outcome unknown" error and are never automatically retried. The first upgrade conservatively marks legacy `running` jobs failed because older versions did not record whether Telegram delivery had started. This avoids duplicate files, but exactly-once Telegram delivery cannot be guaranteed across a process crash. On graceful shutdown, the worker stops claiming new jobs and waits for already-claimed jobs to finish.

## Network resilience

GitHub file downloads use bounded streaming requests with a 60-second inactivity read timeout. Transient transport failures and HTTP 429/500/502/503/504 responses are retried up to three attempts with exponential backoff and jitter; a valid `Retry-After` header is honored up to 30 seconds. Permanent HTTP errors and GitHub rate-limit responses are surfaced without automatic retry. Telegram API calls use a 60-second session timeout; file uploads receive a dedicated 300-second request timeout. Telegram file uploads are deliberately not retried automatically because a lost response can make delivery ambiguous and a retry could send duplicate files.

## Worker persistence

The production bot uses one SQLite job repository for both enqueueing and worker lifecycle operations. The application-level JobService returns a typed EnqueueResult (queued job ID or a specific rejection reason); the SQLite adapter validates ownership and expiry, enforces global and per-user limits, inserts the job, and consumes the selection inside one `BEGIN IMMEDIATE` transaction. The same repository is passed to the worker gateway for atomic claims and compare-and-set transitions through running, delivering, and terminal states. The legacy enqueue function remains only as a compatibility entry point and is no longer used by the download callback.

## Download disk capacity

Each active download reserves its configured maximum file size before creating a temporary file. Reservations remain held through the Telegram upload and temporary-file cleanup. Concurrent jobs wait for another reservation to be released, and a 64 MiB free-space safety margin is preserved before a new reservation is granted. This coordination is process-local; run one bot polling/worker instance per shared downloads directory. Multiple independent worker processes sharing the same downloads directory require a centralized reservation backend before being supported.

## Tests and CI

Run checks locally with:

```bash
python -m compileall -q bot.py handlers keyboards repositories services workers src tests
python -m pytest -q
```

GitHub Actions runs automatically on pushes to branches matching `work/**`, and can also be started manually with `workflow_dispatch`. The workflow uses Python 3.12 and runs compilation, a bot import smoke test, the unit test suite, and a SQLite queue benchmark against the production repository using a 50,000-job backlog with concurrent claims.

## Architecture

The codebase is being migrated toward domain, application, infrastructure, and worker layers. See [ARCHITECTURE.md](ARCHITECTURE.md) for the current boundaries, [the migration plan](docs/worker-migration-plan.md) for rollout safeguards, and the [production deployment runbook](docs/deployment.md) for single-host Linux/systemd installation, verification, updates, and rollback. For a guided Debian/Ubuntu installation, service controls, journal logs, and safe/full removal, see the [installer guide](docs/installer.md).
