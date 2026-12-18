# GitHub Downloader Bot

A Telegram bot for discovering public GitHub repositories and downloading their source code and release assets directly in Telegram. It provides an interactive menu, repository search, README browsing, release selection, favorites, and a persistent download queue backed by SQLite.

> **Project:** [Univaq/GithubDownloaderBot](https://github.com/Univaq/GithubDownloaderBot)  
> **Default branch:** `main`  
> **Runtime:** Python 3.12+ · aiogram 3 · SQLite

## Contents

- [Features](#features)
- [How it works](#how-it-works)
- [Requirements](#requirements)
- [Quick start](#quick-start)
  - [Windows](#windows-powershell)
  - [Linux and macOS](#linux-and-macos)
- [Configuration](#configuration)
- [Telegram Local Bot API](#telegram-local-bot-api-optional)
- [Debian/Ubuntu interactive installer](#debianubuntu-interactive-installer)
- [Download and queue safety](#download-and-queue-safety)
- [Reliability and recovery](#reliability-and-recovery)
- [Storage and disk usage](#storage-and-disk-usage)
- [Tests and development](#tests-and-development)
- [Production deployment and updates](#production-deployment-and-updates)
- [Project structure](#project-structure)
- [Troubleshooting](#troubleshooting)
- [Documentation](#documentation)

## Features

### GitHub discovery
- Search GitHub repositories by name.
- Browse repository information and its available contents.
- Select a repository through Telegram's interactive buttons.

### Repository content
- Browse and select README files.
- Download repository source code as a ZIP archive.
- Navigate paginated README file lists.

### Releases and assets
- Browse a repository's releases.
- Select release assets for download.
- Deliver selected files to the user in Telegram.

### Telegram experience
- Interactive menus and callback-based navigation.
- Main menu and bot commands: `/start`, `/repo`, and `/menu`.
- Favorites support for keeping useful repositories accessible.
- Download queue with per-user and global limits.
- Progress and completion/error feedback through Telegram.

### Operations
- Optional GitHub token for authenticated API requests.
- Optional Telegram Local Bot API endpoint.
- SQLite-backed persistent job tracking.
- systemd support on Debian/Ubuntu through the interactive manager.
- Service status, restart, and journal log viewing through the manager.

> GitHub API access, Telegram upload limits, repository visibility, and the availability of individual release assets are subject to the relevant service's rules and limits.

## How it works

1. Start the bot in Telegram using `/start`.
2. Search for a repository or open the repository search flow using `/repo`.
3. Select a repository from the results.
4. Choose an available action, such as browsing README files, downloading source code, or viewing releases.
5. Select the requested file or release asset.
6. The job enters the download queue, is processed by the worker, and is delivered to Telegram when successful.

The bot uses the GitHub API to discover repository data and retrieve content. Download jobs are stored in SQLite so queue and worker state are coordinated rather than relying only on in-memory callback state.

## Requirements

- **Python 3.12 or newer.** Python 3.12 is recommended and is used by the project's CI workflow.
- A Telegram bot token, created with [@BotFather](https://t.me/BotFather).
- Outbound HTTPS access to Telegram and GitHub.
- A GitHub personal access token is optional. Without one, GitHub API requests use unauthenticated rate limits.
- On Linux production deployments, systemd and permission to install packages and create a service are required by the interactive installer.

Use the same Python version for the virtual environment and the bot process. Do not reuse a virtual environment created by a different Python installation.

## Quick start

### Windows PowerShell

Check that the Python 3.12 launcher is available:

```powershell
py -3.12 --version
```

Clone the repository and enter its directory:

```powershell
git clone https://github.com/Univaq/GithubDownloaderBot.git
cd GithubDownloaderBot
```

Create a virtual environment and install the project with its test dependencies:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install --prefer-binary -e ".[test]"
```

If PowerShell blocks environment activation, run the environment's Python directly:

```powershell
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install --prefer-binary -e ".[test]"
```

Create a `.env` file in the project root (see [Configuration](#configuration)), then start the bot:

```powershell
python bot.py
```

### Linux and macOS

Clone the default branch and enter the project directory:

```bash
git clone --branch main https://github.com/Univaq/GithubDownloaderBot.git
cd GithubDownloaderBot
```

Create a Python 3.12 virtual environment and install dependencies:

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install --prefer-binary -e ".[test]"
```

Create and edit the environment file:

```bash
cp .env.example .env
```

If the example file is not present in your checkout, create `.env` manually using the variables in [Configuration](#configuration). Add your Telegram bot token, then start the application:

```bash
python bot.py
```

Keep the terminal session alive while running the bot manually. For a production Linux host, use the [systemd deployment guide](docs/deployment.md) or the [interactive installer](docs/installer.md).

## Configuration

The application reads configuration from a `.env` file in the repository root or from environment variables. The following settings are supported:

| Variable | Required | Default | Description |
|---|---:|---|---|
| `BOT_TOKEN` | Yes | — | Telegram bot token from BotFather. |
| `GITHUB_TOKEN` | No | Empty | Optional GitHub token for authenticated API requests and higher API limits. |
| `USE_LOCAL_BOT_API` | No | `false` | Set to `true` to use a separately installed Telegram Local Bot API server. |
| `LOCAL_BOT_API_URL` | No | `http://127.0.0.1:8081` | Base URL of the Local Bot API server. |
| `MAX_CONCURRENT_JOBS` | No | `1` | Concurrent download workers; accepted range is 1–8. |
| `MAX_QUEUE_SIZE` | No | `100` | Maximum number of queued jobs globally. |
| `MAX_DOWNLOAD_MB` | No | `49` | Maximum size reserved for an individual download, in MiB. |

Example:

```dotenv
BOT_TOKEN=replace_with_your_telegram_bot_token
GITHUB_TOKEN=
USE_LOCAL_BOT_API=false
LOCAL_BOT_API_URL=http://127.0.0.1:8081
MAX_CONCURRENT_JOBS=1
MAX_QUEUE_SIZE=100
MAX_DOWNLOAD_MB=49
```

Important configuration notes:

- `BOT_TOKEN` must be set before the bot can start.
- `GITHUB_TOKEN` is optional. Keep the token's permissions as limited as practical.
- `MAX_CONCURRENT_JOBS` accepts values from 1 through 8. Increasing it also increases simultaneous network, memory, disk, and Telegram upload activity. Start with 1.
- `MAX_QUEUE_SIZE` must be a positive integer.
- `MAX_DOWNLOAD_MB` must be a positive integer and must respect the upload limit applicable to the Telegram API endpoint you use.
- The SQLite database is stored at `data/jobs.db`; temporary downloads are stored in `downloads/`.
- Never commit `.env`, tokens, database files, or downloaded content. Restrict the permissions on `.env` (for example, `chmod 600 .env` on Linux).

## Telegram Local Bot API (optional)

The bot can connect to a Telegram Local Bot API server instead of Telegram's hosted Bot API. This is useful when your deployment has a separately configured local API server and needs its supported local-file or upload behavior.

To enable the integration:

1. Install and configure a Telegram Local Bot API server separately. This project does not install, manage, or configure that server.
2. Make sure the server is reachable from the machine running the bot.
3. Set `USE_LOCAL_BOT_API=true`.
4. Set `LOCAL_BOT_API_URL` to the server's HTTP(S) base URL.
5. Restart the bot and inspect its logs for connection or configuration errors.

Example:

```dotenv
USE_LOCAL_BOT_API=true
LOCAL_BOT_API_URL=http://127.0.0.1:8081
```

If the local API server is not running or is not reachable, the bot will not be able to use it. Set `USE_LOCAL_BOT_API=false` to use the standard Telegram Bot API again. Do not expose a local API endpoint publicly without understanding and securing the network access to it.

## Debian/Ubuntu interactive installer

The repository includes a single interactive management menu at `scripts/manage.sh`. It supports installation and routine service operations on Debian/Ubuntu systems using systemd.

Clone the production branch into the documented stable path:

```bash
sudo apt-get update
sudo apt-get install -y git
sudo git clone --branch main https://github.com/Univaq/GithubDownloaderBot.git /opt/github-downloader-bot
cd /opt/github-downloader-bot
sudo bash scripts/manage.sh
```

The menu provides:

1. Easy installation.
2. Service status.
3. Start the bot.
4. Stop the bot.
5. Restart the bot.
6. Log viewer (last 100 lines, custom line count, or live stream).
7. Removal submenu (preserve data, or full removal).
0. Exit.

During installation, the script installs operating-system prerequisites, checks the Python version, creates a dedicated unprivileged `githubbot` account, creates a virtual environment, installs the project, asks for the Telegram token without echoing it, writes a mode-600 `.env`, and installs/enables a systemd service. Existing `.env` files are preserved.

The service runs as `githubbot`. Application code and the virtual environment are root-owned; `data/` and `downloads/` are writable by the service account. Keep the checkout at `/opt/github-downloader-bot` after setup because the systemd unit stores absolute paths. The installer requires the checkout to be directly under `/opt`.

### Logs and removal

Use option 6 to inspect recent service logs or follow them live. The logs are collected by systemd-journald.

The removal submenu offers two modes:

- **Remove program, keep data:** removes the service, code, and virtual environment but preserves `.env`, SQLite data, and downloads.
- **Remove everything:** deletes the service, code, virtual environment, `.env`, database, downloads, and installation directory. This is destructive and requires the exact confirmation word `DELETE`.

Back up `.env`, `data/`, and `downloads/` before full removal if you may need them later. The manager does not globally purge system journal logs.

See [docs/installer.md](docs/installer.md) for the full installer guide and limitations.

## Download and queue safety

The bot applies several safeguards to user-selected downloads:

- The global queue accepts at most the configured number of queued jobs (100 by default).
- Each Telegram user may have at most 5 queued, running, or delivering jobs.
- The per-user limit is checked in the same SQLite write transaction as enqueueing, preventing concurrent callbacks from bypassing the limit.
- Download URLs must use HTTPS and an explicitly allowed GitHub asset host.
- Redirect destinations are validated before they are requested.
- User-controlled and GitHub-provided filenames are reduced to a safe basename, stripped of control characters, and limited to 128 characters.
- Failure logs and persisted job errors omit raw exception messages to reduce the risk of leaking signed download URLs or query tokens.

These checks reduce common abuse and path-handling risks; they do not replace host security, least-privilege permissions, backups, or sensible resource limits.

## Reliability and recovery

### Persistent job lifecycle

The production worker uses a shared SQLite job repository for enqueueing, claiming, and lifecycle transitions. A job moves through these states:

`queued → running → delivering → completed`

Failures are recorded as terminal job errors. Claims use `BEGIN IMMEDIATE` transactions, and state changes use compare-and-set checks against the expected previous status. This prevents independent workers from claiming the same queued row or overwriting an unexpected state.

### Restart behavior and delivery guarantees

- On startup, jobs left in `running` are returned to `queued`.
- Jobs left in `delivering` are marked failed with an explicit **delivery outcome unknown** status and are not automatically retried.
- The first upgrade conservatively marks legacy `running` jobs failed because older versions did not record whether Telegram delivery had started.
- On graceful shutdown, the worker stops claiming new jobs and waits for already-claimed jobs to finish.

Exactly-once Telegram delivery cannot be guaranteed across a process crash. A delivery request may reach Telegram even if the bot loses the response; automatically retrying such a request could send a duplicate file. For that reason, ambiguous deliveries are not automatically repeated.

## Network resilience

- GitHub file downloads use bounded streaming requests and a 60-second inactivity read timeout.
- Transient transport failures and HTTP 429/500/502/503/504 responses are retried up to three attempts with exponential backoff and jitter.
- A valid `Retry-After` header is honored up to 30 seconds.
- Permanent HTTP errors and GitHub rate-limit responses are surfaced without automatic retry.
- Telegram API calls use a 60-second session timeout.
- Telegram file uploads use a dedicated 300-second request timeout.
- Telegram uploads are deliberately not retried automatically because a lost response can make delivery ambiguous.

## Storage and disk usage

Each active download reserves its configured maximum file size before creating a temporary file. The reservation remains held through the Telegram upload and temporary-file cleanup. Concurrent jobs wait for a reservation to become available, and the bot preserves a 64 MiB free-space safety margin before granting a new reservation.

Temporary files owned by the bot use the `ghbot_*.tmp` naming pattern. Startup cleanup removes orphaned temporary files, and periodic cleanup removes stale files older than seven days.

Disk reservations are process-local. Run one bot polling/worker instance per shared downloads directory. Multiple independent worker processes sharing the same downloads directory are not supported without a centralized reservation backend.

The SQLite database uses local storage and WAL behavior. Do not place the database on NFS or another network filesystem, and do not run multiple bot instances against the same database.

## Tests and development

Install the test extras:

```bash
python -m pip install -e ".[test]"
```

Run the compilation and test suite:

```bash
python -m compileall -q bot.py handlers keyboards repositories services workers src tests
python -m pytest -q
```

The optional test dependencies include pytest, pytest-asyncio, and Ruff. GitHub Actions uses Python 3.12 and runs compilation, a bot import smoke test, the unit test suite, and a SQLite queue benchmark against the production repository using a 50,000-job backlog with concurrent claims.

The workflow is configured to run on pushes to branches matching `work/**` and can also be started manually with `workflow_dispatch`. Check the Actions tab for the result of a specific commit; do not assume a check passed unless a run is shown as successful.

## Production deployment and updates

For production, run one systemd-managed bot instance per bot token and downloads directory. The [deployment runbook](docs/deployment.md) covers service setup, verification, backups, updates, rollback, and operational boundaries.

Before updating:

1. Review the target commit and its CI result.
2. Stop the service and wait for it to exit.
3. Back up the SQLite database using SQLite's backup API or the `sqlite3` `.backup` command. Do not copy only the main database file while the service is running because WAL data may still be in a sidecar file.
4. Update the checked-out revision and install dependencies using the existing virtual environment.
5. Start the service and inspect status and logs.
6. If startup or smoke tests fail, stop the service, restore the previous application revision and (if a schema migration was involved) its matching database backup, then start and verify again.

Keep backups outside the repository and restrict access because the database contains user and job metadata.

## Project structure

The repository is organized around Telegram handlers, application services, infrastructure adapters, and background workers. The codebase is being migrated toward clearer domain, application, infrastructure, and worker boundaries.

| Path | Responsibility |
|---|---|
| `bot.py` | Application entry point, bot/dispatcher setup, router registration, and worker lifecycle. |
| `handlers/` | Telegram commands, menus, repository search, README, source-code, release, and favorites interactions. |
| `keyboards/` | Telegram inline keyboard construction. |
| `repositories/` | Existing persistence and database support. |
| `services/` | GitHub API and application-facing services. |
| `workers/` | Background download worker. |
| `src/github_bot/` | Newer application, infrastructure, and worker layers. |
| `tests/` | Automated tests. |
| `scripts/manage.sh` | Debian/Ubuntu interactive installer and service manager. |
| `docs/` | Architecture, migration, installer, and deployment documentation. |

## Troubleshooting

### The bot does not start

- Confirm `BOT_TOKEN` is present and valid.
- Confirm the virtual environment was created with Python 3.12 or newer.
- Install dependencies again with the same interpreter used to run `bot.py`.
- Inspect the application output or systemd journal for the first traceback or configuration error.

### GitHub search or requests fail

- Confirm the host has outbound HTTPS access.
- Check whether the GitHub API rate limit has been reached.
- Configure `GITHUB_TOKEN` if authenticated API access is appropriate.
- Confirm the repository is public or that the configured token has the required access.

### Telegram uploads fail

- Check the configured download size against the upload limits of the Telegram API endpoint in use.
- Confirm sufficient free disk space is available.
- If using the Local Bot API, verify that its service is running and that `LOCAL_BOT_API_URL` is reachable from the bot host.
- Inspect logs for the underlying HTTP status or Telegram API error.

### A systemd service needs inspection

```bash
sudo systemctl status github-downloader-bot --no-pager
sudo journalctl -u github-downloader-bot -n 100 --no-pager
sudo journalctl -u github-downloader-bot -f
```

A service restart sends a normal termination signal to the existing process before starting a new one. Seeing a SIGTERM message during an intentional `systemctl restart` is expected; check the subsequent startup lines to confirm the service is running again.

## Documentation

- [Architecture overview](ARCHITECTURE.md)
- [Worker migration plan](docs/worker-migration-plan.md)
- [Production deployment runbook](docs/deployment.md)
- [Interactive installer and manager](docs/installer.md)
- [GitHub repository](https://github.com/Univaq/GithubDownloaderBot)
- [Telegram Bot API documentation](https://core.telegram.org/bots/api)
- [Telegram Local Bot API documentation](https://github.com/tdlib/telegram-bot-api)

## License

See the repository's [LICENSE](LICENSE) file for licensing terms.
