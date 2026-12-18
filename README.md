# GitHub Downloader Bot

A Telegram bot for finding public GitHub repositories and downloading source archives or release assets directly in Telegram.

**Repository:** [Univaq/GithubDownloaderBot](https://github.com/Univaq/GithubDownloaderBot) · **Runtime:** Python 3.12+ · **Stack:** aiogram 3, SQLite

## Features

- Search public GitHub repositories and browse repository details.
- Read repository README files.
- Download repository source code as ZIP archives.
- Browse releases and download individual release assets.
- Save favorite repositories.
- Track downloads in a persistent SQLite-backed queue.
- Configure public or private access with an allowed Telegram user list.
- Apply per-user and global queue limits and download safety checks.
- Use an optional Telegram Local Bot API server.
- Manage a Linux installation, service, logs, updates, and removal from an interactive menu.

## Install on Debian or Ubuntu

The recommended production setup uses the built-in installer:

```bash
sudo bash -c "$(curl -fsSL https://raw.githubusercontent.com/Univaq/GithubDownloaderBot/main/install.sh)"
```

The installer prepares Python 3.12+, creates a dedicated unprivileged service account and virtual environment, configures the bot, and installs the systemd service.

After installation, open the management menu at any time:

```bash
github-bot
```

The menu includes installation/repair, updates from GitHub, service controls, logs and diagnostics, optional Local Bot API setup, and uninstall options.

See the [installer guide](docs/installer.md) for details.

## Quick start (manual)

Requirements: Python 3.12+, a Telegram bot token from [@BotFather](https://t.me/BotFather), and outbound HTTPS access.

```bash
git clone --branch main https://github.com/Univaq/GithubDownloaderBot.git
cd GithubDownloaderBot
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install --prefer-binary -e .
cp .env.example .env
```

Set your `BOT_TOKEN` in `.env`, then run:

```bash
python bot.py
```

On Windows, create the virtual environment with `py -3.12 -m venv .venv`, activate it from PowerShell, and install with `python -m pip install --prefer-binary -e .`.

## Configuration

The bot reads settings from a `.env` file in the project root or from environment variables.

| Variable | Required | Default | Purpose |
|---|---:|---|---|
| `BOT_TOKEN` | Yes | — | Telegram bot token. |
| `GITHUB_TOKEN` | No | Empty | Authenticated GitHub API requests and higher rate limits. |
| `ACCESS_MODE` | No | `public` | Set to `private` to restrict access. |
| `ALLOWED_USER_IDS` | No | Empty | Comma-separated Telegram user IDs allowed in private mode. |
| `MAX_CONCURRENT_JOBS` | No | `1` | Download workers (1–8). |
| `MAX_QUEUE_SIZE` | No | `100` | Maximum global queued jobs. |
| `MAX_DOWNLOAD_MB` | No | `49` | Maximum individual download size in MiB. |
| `USE_LOCAL_BOT_API` | No | `false` | Enable a separately running Telegram Local Bot API server. |
| `LOCAL_BOT_API_URL` | No | `http://127.0.0.1:8081` | Local Bot API endpoint. |

Example:

```dotenv
BOT_TOKEN=your_telegram_bot_token
GITHUB_TOKEN=
ACCESS_MODE=public
ALLOWED_USER_IDS=
MAX_CONCURRENT_JOBS=1
MAX_QUEUE_SIZE=100
MAX_DOWNLOAD_MB=49
USE_LOCAL_BOT_API=false
LOCAL_BOT_API_URL=http://127.0.0.1:8081
```

**Private mode:** Set `ACCESS_MODE=private` and add permitted numeric Telegram user IDs to `ALLOWED_USER_IDS`, separated by commas. Include your own ID to retain administrator access. Unauthorized updates are silently ignored.

Keep `.env` private and never commit tokens or runtime data.

## Telegram Local Bot API (optional)

A Local Bot API server can be configured instead of Telegram's hosted Bot API. The Linux management menu provides a guided setup using Docker. You will need an API ID and API Hash from [my.telegram.org](https://my.telegram.org/apps).

Set `USE_LOCAL_BOT_API=true` and configure `LOCAL_BOT_API_URL`. Do not expose the endpoint publicly without appropriate network security.

## Data and operational notes

- SQLite job data is stored in `data/jobs.db`; temporary downloads are stored in `downloads/`.
- The queue persists job state across restarts. Ambiguous Telegram deliveries are not automatically retried, to avoid duplicate file delivery.
- Run one bot instance per bot token and downloads directory. Do not share the SQLite database across multiple bot instances or place it on NFS/network storage.
- GitHub API limits, Telegram upload limits, repository visibility, and asset availability still apply.

## Development and tests

```bash
python -m pip install --prefer-binary -e ".[test]"
python -m compileall -q bot.py handlers keyboards repositories services workers src tests
python -m pytest -q
```

GitHub Actions runs the project's checks on pushes to `main` and `work/**` branches. See the [Actions page](https://github.com/Univaq/GithubDownloaderBot/actions) for CI results.

## Documentation

- [Production deployment and recovery](docs/deployment.md)
- [Installer and management menu](docs/installer.md)
- [Architecture overview](ARCHITECTURE.md)

## License

See [LICENSE](LICENSE) for licensing terms.
