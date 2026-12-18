# Interactive installer and manager

A single interactive menu is provided by `scripts/manage.sh`. It installs and manages the bot on Debian/Ubuntu Linux with systemd.

## Requirements

- Debian/Ubuntu with systemd and outbound HTTPS access.
- Python 3.12 or newer.
- A Telegram bot token.
- Run the menu with `sudo` so it can install packages and create the system service.

## Start the menu

Clone the production branch into a stable location, then open the menu:

```bash
sudo apt-get update
sudo apt-get install -y git
sudo git clone --branch work/production-hardening https://github.com/Univaq/GithubDownloaderBot.git /opt/github-downloader-bot
cd /opt/github-downloader-bot
sudo bash scripts/manage.sh
```

The menu contains:

1. Easy installation.
2. Service status.
3. Start the bot.
4. Stop the bot.
5. Restart the bot.
6. Log viewer (last 100 lines, custom line count, or live stream).
7. Removal submenu (preserve data, or full destructive removal).
0. Exit.

During installation, the script installs OS prerequisites, checks Python, creates the dedicated unprivileged `githubbot` account, creates a virtual environment, installs the project, asks for the Telegram token without echoing it, writes a mode-600 `.env`, and installs/enables a systemd service. Existing `.env` files are preserved. The service runs as `githubbot`; application code and the virtual environment are root-owned, while `data/` and `downloads/` are writable by the service account.

Keep the checkout at its installation path after setup because systemd stores absolute paths in its unit file. The installer requires the checkout to be directly under `/opt` (the documented path `/opt/github-downloader-bot` is recommended). This is required because the systemd unit enables `ProtectHome=true`, and the installer refuses paths under `/home` or paths supplied through an `INSTALL_DIR` environment override.

## Logs

Logs are collected by systemd-journald. Use option 6 in the menu to inspect recent logs or follow them live. The installer does not create a second log file or perform a global journal cleanup. Journal retention is controlled by the host's journald configuration.

## Removal

Option 7 opens the removal submenu:

- **Remove program, keep data:** removes the service, code, and virtual environment but preserves `.env`, SQLite data, and downloads.
- **Remove everything:** deletes the service, code, virtual environment, `.env`, database, downloads, and installation directory. This option requires confirmation and the exact word `DELETE`.

The command never runs `journalctl --vacuum-*` because that could delete logs belonging to other services. Existing system journal entries may remain until normal journal retention removes them. Back up `data/`, `downloads/`, and `.env` before full removal if you may need them later.

## Scope

- Debian/Ubuntu and systemd only.
- It does not configure a firewall, domain, reverse proxy, or Telegram Local Bot API server.
- It checks for Python 3.12+ but does not install a newer Python interpreter automatically.
- Run one bot instance per bot token and one worker process per downloads directory.
