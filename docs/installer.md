# One-command installer and management menu

The supported entry point is the root-level `install.sh`. On a fresh Debian or Ubuntu server, run:

```bash
sudo bash -c "$(curl -fsSL https://raw.githubusercontent.com/Univaq/GithubDownloaderBot/main/install.sh)"
```

The bootstrap installs the small set of download tools, retrieves the official `main` branch into `/opt/github-downloader-bot`, and opens the interactive management menu. Re-running the command reuses an existing Git checkout and does not delete application data.

## Supported systems

- Debian and Ubuntu with systemd and APT.
- Outbound HTTPS access to GitHub, Telegram, and package repositories.
- A Telegram bot token for the initial application setup.
- Root privileges (the command above requests them before execution).

## Management menu

The interactive menu is provided by `scripts/manage.sh` in the checked-out project and is opened automatically by `install.sh`. It includes:

1. Install the bot.
2. Update the bot from its currently checked-out branch.
3. View service status.
4. Start the service.
5. Stop the service.
6. Restart the service.
7. View recent, custom-length, or live logs.
8. Uninstall the bot, with a choice to preserve data or remove all project data.
9. Install and manage the optional Telegram Local Bot API.
0. Exit.

During application installation, the manager installs APT prerequisites, checks for Python 3.12 or newer, creates the dedicated unprivileged `githubbot` account, creates a virtual environment, installs the project, asks for the Telegram token without echoing it, writes a mode-600 `.env`, and installs/enables a systemd service. Existing `.env` files are preserved. The service runs as `githubbot`; application code and the virtual environment are root-owned, while `data/` and `downloads/` are writable by the service account.

## Current limitations

- The application installer currently checks for Python 3.12 or newer; it does not yet provision a newer Python interpreter automatically when the distribution's packages are older.
- The manager's Update action updates the currently checked-out branch. It does not silently switch branches.
- Local Telegram Bot API setup is optional and installs Docker Engine through APT when required.
- The management menu is currently maintained in `scripts/manage.sh`; `install.sh` is the one-command bootstrap and launcher.

## Removal and data safety

The removal menu offers two distinct choices:

- **Remove application, keep data:** removes the service, source code, and virtual environment while preserving `.env`, SQLite data, and downloads.
- **Completely remove project data:** removes the service, code, virtual environment, `.env`, database, downloads, and installation directory. This destructive action requires an explicit confirmation phrase.

The installer does not globally clear systemd journal logs. Back up `data/`, `downloads/`, and `.env` before choosing complete removal if you may need them later.
