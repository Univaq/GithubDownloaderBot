# Production deployment runbook

This runbook deploys the bot as a single long-running Linux service. The application uses local SQLite/WAL storage and a process-local disk reservation manager; do not run multiple bot instances against the same downloads directory or database.

## 1. Prepare the host

- Use a supported Linux host with Python 3.12 and outbound HTTPS access to Telegram and GitHub.
- Create a dedicated, unprivileged service account.
- Place the repository in a stable directory such as `/opt/github-downloader-bot`.
- Ensure the service account owns the application directory. The process must be able to write to the `data/` and `downloads/` directories.
- Keep the SQLite database and downloads on a local filesystem. Do not put the WAL database on NFS or another network filesystem.

Example (adjust account and paths to your host):

```bash
sudo useradd --system --create-home --home-dir /opt/github-downloader-bot --shell /usr/sbin/nologin githubbot
sudo chown -R githubbot:githubbot /opt/github-downloader-bot
sudo -u githubbot mkdir -p /opt/github-downloader-bot/data /opt/github-downloader-bot/downloads
cd /opt/github-downloader-bot
sudo -u githubbot python3.12 -m venv .venv
sudo -u githubbot .venv/bin/python -m pip install --upgrade pip
sudo -u githubbot .venv/bin/python -m pip install -e .
```

## 2. Configure secrets and limits

Create `.env` in the repository root and restrict its permissions:

```dotenv
BOT_TOKEN=replace_with_real_telegram_bot_token
GITHUB_TOKEN=
USE_LOCAL_BOT_API=false
LOCAL_BOT_API_URL=http://127.0.0.1:8081
MAX_CONCURRENT_JOBS=1
MAX_QUEUE_SIZE=100
MAX_DOWNLOAD_MB=49
```

```bash
sudo chown githubbot:githubbot .env
sudo chmod 600 .env
```

A GitHub token is optional; omitting it uses unauthenticated GitHub API limits. Keep `USE_LOCAL_BOT_API=false` unless a separately managed, reachable Telegram Local Bot API server is intentionally configured. `MAX_CONCURRENT_JOBS` accepts 1–8 and defaults to 1. Start conservatively; increasing concurrency also increases simultaneous network, memory, disk and Telegram upload activity. The configured download limit must remain within the Telegram Bot API upload limit applicable to your deployment.

For a private bot, set `ACCESS_MODE=private` and provide a comma-separated `ALLOWED_USER_IDS` list. Include the administrator's Telegram user ID to retain access. Unauthorized updates are silently ignored by the bot.\n\nNever commit `.env`, tokens, the database, or downloaded files.

## 3. Install a systemd service

Create `/etc/systemd/system/github-downloader-bot.service` (replace the path/account if different):

```ini
[Unit]
Description=GitHub Downloader Telegram Bot
Wants=network-online.target
After=network-online.target

[Service]
Type=simple
User=githubbot
Group=githubbot
WorkingDirectory=/opt/github-downloader-bot
EnvironmentFile=/opt/github-downloader-bot/.env
ExecStart=/opt/github-downloader-bot/.venv/bin/python /opt/github-downloader-bot/bot.py
Restart=on-failure
RestartSec=5
TimeoutStopSec=310
KillSignal=SIGTERM
NoNewPrivileges=true
PrivateTmp=true
ProtectSystem=full
ProtectHome=true
ReadWritePaths=/opt/github-downloader-bot/data /opt/github-downloader-bot/downloads

[Install]
WantedBy=multi-user.target
```

Then enable and start it:

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now github-downloader-bot
sudo systemctl status github-downloader-bot
sudo journalctl -u github-downloader-bot -f
```

The service must be the only polling/worker instance using this bot token and these local data directories. Do not start a second copy manually while systemd is running it.

## 4. Verify the deployment

- Confirm systemd reports the service as active.
- Inspect logs for successful startup and absence of configuration/database errors.
- Send a harmless search request to the Telegram bot.
- In a controlled test, enqueue a small public GitHub release asset and confirm it is delivered.
- Confirm the downloaded temporary file is removed after delivery.
- Restart the service once during a quiet period and verify it starts cleanly. Jobs already in the ambiguous `delivering` state are intentionally not retried automatically, to avoid duplicate Telegram uploads.
- Confirm the host has enough free disk space for the configured maximum download size plus the 64 MiB safety margin per reservation.

## 5. Updates and rollback

For each update:

1. Review the target commit and its CI result before deployment.
2. Stop the service and wait for it to exit:
   `sudo systemctl stop github-downloader-bot`.
3. Back up the database using SQLite's backup API or `sqlite3`'s `.backup` command. Do not rely on copying only the main database file while the service is running; WAL data may still be in the sidecar file.
4. Update the checked-out revision, then install dependencies with the existing virtual environment:
   `sudo -u githubbot /opt/github-downloader-bot/.venv/bin/python -m pip install -e .`.
5. Start the service and inspect status and logs.
6. If startup or the smoke test fails, stop the service, restore the previous application revision and (if a migration changed the schema) the matching database backup, then start and verify again.

Keep backups outside the repository and restrict access because the database contains user and job metadata.

## 6. Operational boundaries

- One bot process per bot token and one worker process per downloads directory.
- SQLite WAL is intended for a single host with local storage, not multi-host shared writes.
- Disk reservations are process-local; multiple independent workers are not supported.
- Telegram upload requests are not automatically retried because their outcome can be ambiguous.
- Monitor disk space, service restarts, Telegram/GitHub API errors, queue growth, and SQLite lock latency.
- The CI benchmark is a controlled synthetic workload against the production repository/schema, not a guarantee of production throughput. Re-run it on representative hardware before materially increasing concurrency.
