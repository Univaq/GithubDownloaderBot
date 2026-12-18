# Installer and service manager

The repository includes `scripts/manage.sh` for installing and operating the bot on Debian/Ubuntu Linux with systemd.

## Requirements

- Debian/Ubuntu host with systemd and outbound HTTPS access.
- Python 3.12 or newer (the installer checks the version; it does not install an unsupported Python release).
- A Telegram bot token.
- Run installation and removal commands with `sudo`.

Run the script from the checked-out repository directory. The default installation directory is that checkout. Keep it at a stable path (preferably `/opt/github-downloader-bot`) and do not move it after installation: systemd stores absolute paths in its unit file.

## Install

```bash
git clone --branch work/production-hardening https://github.com/Univaq/GithubDownloaderBot.git /opt/github-downloader-bot
cd /opt/github-downloader-bot
sudo bash scripts/manage.sh install
```

The installer installs OS prerequisites, checks Python, creates the dedicated unprivileged `githubbot` account, creates a virtual environment, installs the project, asks for the Telegram token without echoing it, writes a mode-600 `.env`, and installs/enables a systemd service. Existing `.env` files are preserved and are not overwritten. The service runs as `githubbot`; application code and the virtual environment are root-owned, while `data/` and `downloads/` are writable by the service account.

Review the generated `.env` before starting if you need non-default settings. Do not paste tokens into shell command arguments or commit `.env`.

## Commands

Run these from the checkout directory:

```bash
sudo bash scripts/manage.sh status
sudo bash scripts/manage.sh start
sudo bash scripts/manage.sh stop
sudo bash scripts/manage.sh restart
sudo bash scripts/manage.sh logs          # last 100 lines
sudo bash scripts/manage.sh logs 300      # last 300 lines
sudo bash scripts/manage.sh logs --follow # live log stream
```

Logs are collected by systemd-journald. The installer does not create a second log file or perform a global journal cleanup. Journal retention is controlled by the host's journald configuration.

## Remove

Safe removal removes the service unit, virtual environment, and application source but preserves `.env`, SQLite data, and downloaded files in the installation directory:

```bash
sudo bash scripts/manage.sh uninstall
```

Full removal is destructive. It also deletes `.env`, the SQLite database, downloads, and the installation directory. It requires interactive confirmation and the exact word `DELETE`:

```bash
sudo bash scripts/manage.sh uninstall --purge-data
```

The command never runs `journalctl --vacuum-*` because that would delete logs belonging to other services too. Existing system journal entries may remain until normal journal retention removes them. Back up `data/`, `downloads/`, and `.env` before a full removal if you may need them later.

## Scope and limitations

- The installer currently targets Debian/Ubuntu and systemd; it does not configure a firewall, domain, reverse proxy, or Telegram Local Bot API server.
- It does not automatically upgrade the operating system's Python interpreter.
- Run one bot instance per bot token and one worker process per downloads directory.
