# One-command Linux installer and management dashboard

The root-level `install.sh` is the only supported entry point for installing and managing the bot on a Debian or Ubuntu server with systemd.

## Install or open the dashboard

Run this single command as root:

```bash
sudo bash -c "$(curl -fsSL https://raw.githubusercontent.com/Univaq/GithubDownloaderBot/main/install.sh)"
```

The script performs the bootstrap and opens the interactive dashboard. The dashboard's functions are embedded in the same `install.sh`; users do not need to clone the repository, enter a project directory, or run a second management script.

## What the installer does

On a fresh server, the script:

1. Checks that the system is Debian or Ubuntu and that systemd is available.
2. Installs the small bootstrap prerequisites (APT, Git, curl, and CA certificates).
3. Clones the official `main` branch into `/opt/github-downloader-bot`.
4. Opens the built-in management dashboard.
5. On Install / Repair, installs application prerequisites and checks for Python 3.12 or newer.
6. If the system does not have a suitable Python, installs the `uv` Python manager and provisions a managed Python 3.12 runtime under `/opt/github-downloader-bot-python`.
7. Creates the unprivileged `githubbot` service account, Python virtual environment, application dependencies, protected `.env` file, and systemd service.
8. Enables the service and offers to start it.

The Telegram bot token is requested without echoing it. A GitHub token is optional. Existing `.env`, database, and download data are preserved during a repair/reinstall.

## Existing installations

If `/opt/github-downloader-bot` is already a Git checkout, the bootstrap checks for local modifications before synchronizing it with `origin/main`. It refuses to overwrite a dirty working tree. If the current branch is not `main`, or has diverged, the previous branch is retained under a local `backup/pre-installer-*` branch before the checkout is moved to the production `main` branch.

The updater inside the dashboard also requires a clean working tree and only updates `main` using a fast-forward merge. It does not reset or clean local changes.

## Dashboard options

- **Install / Repair Bot** — install dependencies, configure the bot, create/update the virtual environment and systemd service.
- **Update from GitHub (main)** — fetch and fast-forward to the latest production revision, reinstall dependencies, and restart the service.
- **Service Status** — inspect the systemd service.
- **Start / Stop / Restart Service** — control the bot without entering Linux commands.
- **Logs & Diagnostics** — inspect recent logs, choose a line count, or follow live logs.
- **Telegram Local Bot API** — optionally install Docker Engine, configure and launch the Telegram Local Bot API container, check the endpoint, and inspect its logs. The setup requires the Telegram API ID and API Hash from [my.telegram.org/apps](https://my.telegram.org/apps). The API container binds to localhost only.
- **Uninstall / Remove** — choose between preserving application data or completely removing project data.

The dashboard displays the installation state, current Git revision, bot service status, and whether the bot is configured for the cloud or local Telegram API.

## Python runtime and supported systems

- Debian or Ubuntu with APT and systemd.
- Outbound HTTPS access to GitHub, Telegram, package repositories, and (if needed) the Astral installer/Python distribution host.
- Python 3.12 or newer. The installer uses a system interpreter when it meets the requirement; otherwise it provisions Python 3.12 with `uv`.
- Root privileges for package installation, service creation, and system configuration.

The managed Python runtime is installed outside the project checkout so it does not interfere with Git updates. A full project removal deletes this runtime only when the installer created its ownership marker. Docker Engine is not removed because it may be shared by other applications.

## Removal and data safety

The removal menu offers two distinct choices:

- **Remove application, keep data:** stops and removes the bot service, source code, and virtual environment while preserving `.env`, SQLite data, and downloads. A configured Local Bot API container and its credentials are retained.
- **Completely remove project data:** removes the bot service, source code, virtual environment, `.env`, database, downloads, Local Bot API container/configuration, and the installation directory. The managed Python runtime is also removed only if it was created by this installer. This destructive action requires confirmation and the exact word `DELETE`.

Docker Engine itself is left installed. System journal history is not globally purged. Back up `.env`, `data/`, and `downloads/` before full removal if you may need them later.

## Implementation note

The root-level `install.sh` contains both the bootstrap and the complete interactive management dashboard. `scripts/manage.sh` remains in the repository as a legacy compatibility script; the one-command installer does not execute it.
