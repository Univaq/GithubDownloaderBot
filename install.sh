#!/usr/bin/env bash
# GitHub Downloader Bot — one-command installer and manager bootstrap.
# Supported platforms: Debian/Ubuntu with systemd.
set -Eeuo pipefail

readonly REPO_URL="https://github.com/Univaq/GithubDownloaderBot.git"
readonly REPO_BRANCH="main"
readonly INSTALL_DIR="/opt/github-downloader-bot"

C_RESET="" C_BOLD="" C_CYAN="" C_GREEN="" C_YELLOW="" C_RED=""
if [[ -t 1 && -z "${NO_COLOR:-}" ]]; then
  C_RESET=$'\033[0m'
  C_BOLD=$'\033[1m'
  C_CYAN=$'\033[38;5;81m'
  C_GREEN=$'\033[38;5;78m'
  C_YELLOW=$'\033[38;5;221m'
  C_RED=$'\033[38;5;203m'
fi

say()  { printf '%b\n' "${C_CYAN}[INFO]${C_RESET} $*"; }
ok()   { printf '%b\n' "${C_GREEN}[ OK ]${C_RESET} $*"; }
warn() { printf '%b\n' "${C_YELLOW}[WARN]${C_RESET} $*" >&2; }
fail() { printf '%b\n' "${C_RED}[FAIL]${C_RESET} $*" >&2; exit 1; }

trap 'status=$?; printf "\n%bBootstrap failed (exit %s).%b\n" "$C_RED" "$status" "$C_RESET" >&2; exit "$status"' ERR

show_banner() {
  printf '\n%b' "$C_CYAN"
  cat <<'BANNER'
  ╭────────────────────────────────────────────────────────────╮
  │                                                            │
  │       GITHUB DOWNLOADER BOT  ·  INSTALLATION WIZARD         │
  │                                                            │
  │       One command. Guided setup. Simple management.        │
  │                                                            │
  ╰────────────────────────────────────────────────────────────╯
BANNER
  printf '%b\n\n' "$C_RESET"
}

require_root() {
  if [[ "${EUID}" -ne 0 ]]; then
    fail "Administrator permission is required. Run: sudo bash -c \"\$(curl -fsSL https://raw.githubusercontent.com/Univaq/GithubDownloaderBot/main/install.sh)\""
  fi
}

check_platform() {
  [[ -r /etc/os-release ]] || fail "Cannot identify this Linux distribution."
  # shellcheck disable=SC1091
  . /etc/os-release
  case "${ID:-}" in
    ubuntu|debian) ;;
    *) fail "This installer currently supports Ubuntu and Debian only (detected: ${PRETTY_NAME:-unknown})." ;;
  esac
  command -v systemctl >/dev/null 2>&1 || fail "systemd is required on this host."
  systemctl is-system-running >/dev/null 2>&1 || {
    state="$(systemctl is-system-running 2>/dev/null || true)"
    [[ "$state" == "degraded" ]] || fail "systemd is not running normally (state: ${state:-unknown})."
  }
  say "Detected ${PRETTY_NAME:-Linux}."
}

install_bootstrap_dependencies() {
  command -v apt-get >/dev/null 2>&1 || fail "APT package manager is required."
  say "Installing the small set of required system tools..."
  export DEBIAN_FRONTEND=noninteractive
  apt-get update
  apt-get install -y --no-install-recommends ca-certificates curl git
}

prepare_project() {
  if [[ -d "$INSTALL_DIR/.git" ]]; then
    say "Existing project installation found."
    git -C "$INSTALL_DIR" remote get-url origin >/dev/null 2>&1 ||
      fail "The existing project directory has no valid Git origin. Nothing was changed."
    return
  fi

  if [[ -e "$INSTALL_DIR" ]]; then
    fail "$INSTALL_DIR already exists but is not a Git checkout. Move it aside or back it up, then run this installer again. Nothing was deleted."
  fi

  say "Downloading the official ${REPO_BRANCH} branch..."
  install -d -m 755 "$(dirname "$INSTALL_DIR")"
  git clone --depth 1 --branch "$REPO_BRANCH" "$REPO_URL" "$INSTALL_DIR"
  ok "Project files downloaded to $INSTALL_DIR."
}

launch_manager() {
  [[ -f "$INSTALL_DIR/bot.py" && -f "$INSTALL_DIR/pyproject.toml" ]] ||
    fail "The downloaded repository does not look like the expected application."
  chmod 750 "$INSTALL_DIR/install.sh"
  say "Opening the built-in management dashboard..."
  cd "$INSTALL_DIR"
  exec bash "$INSTALL_DIR/install.sh" --menu
}

main() {
  show_banner
  require_root "$@"
  check_platform
  install_bootstrap_dependencies
  prepare_project
  launch_manager
}\n\n# Embedded management menu\n#/usr/bin/env bash
set -Eeuo pipefail

SERVICE_NAME="github-downloader-bot"
SERVICE_USER="githubbot"
SERVICE_GROUP="githubbot"
SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"
SOURCE_DIR="$SCRIPT_DIR"
INSTALL_DIR="$SOURCE_DIR"
PYTHON_BIN=""
VERSION="2.1.0"

# Terminal styling (automatically disabled when output is not interactive).
if [[ -t 1 && -z "${NO_COLOR:-}" ]]; then
  C_RESET=$'\033[0m'
  C_BOLD=$'\033[1m'
  C_DIM=$'\033[2m'
  C_BLUE=$'\033[38;5;75m'
  C_CYAN=$'\033[38;5;80m'
  C_GREEN=$'\033[38;5;78m'
  C_YELLOW=$'\033[38;5;221m'
  C_RED=$'\033[38;5;203m'
  C_WHITE=$'\033[38;5;255m'
else
  C_RESET="" C_BOLD="" C_DIM="" C_BLUE="" C_CYAN=""
  C_GREEN="" C_YELLOW="" C_RED="" C_WHITE=""
fi

log()  { printf '\n%s[+]%s %s\n' "$C_GREEN" "$C_RESET" "$*"; }
info() { printf '%s[i]%s %s\n' "$C_CYAN" "$C_RESET" "$*"; }
warn() { printf '\n%s[!]%s %s\n' "$C_YELLOW" "$C_RESET" "$*" >&2; }
die()  { printf '\n%s[x]%s %s\n' "$C_RED" "$C_RESET" "$*" >&2; }
pause() { printf '\n%sPress Enter to continue...%s' "$C_DIM" "$C_RESET"; read -r _ || true; }
prompt() { printf '%s%s%s' "$C_CYAN" "$1" "$C_RESET"; }

need_root() {
  if [[ "$EUID" -ne 0 ]]; then
    die "Run this operation as root: sudo bash scripts/manage.sh"
    return 1
  fi
}

confirm() {
  local answer
  read -r -p "$1 [y/N]: " answer
  [[ "${answer,,}" == "y" || "${answer,,}" == "yes" ]]
}

safe_install_path() {
  # The systemd service uses ProtectHome=true; installation must stay in /opt.
  if [[ "$INSTALL_DIR" != /opt/* || "$INSTALL_DIR" == /opt ]]; then
    die "The installation directory must be inside /opt. Current path: $INSTALL_DIR"
    return 1
  fi
  if [[ "$INSTALL_DIR" != "$SOURCE_DIR" || "$INSTALL_DIR" == / || -L "$INSTALL_DIR" ]]; then
    die "Run this script from its original checkout directory. Symlinked paths are not supported."
    return 1
  fi
}

git_cmd() {
  git -c "safe.directory=$INSTALL_DIR" -C "$INSTALL_DIR" "$@"
}

service_installed() {
  [[ -f "/etc/systemd/system/${SERVICE_NAME}.service" ]] ||
    systemctl list-unit-files "${SERVICE_NAME}.service" --no-legend 2>/dev/null |
      grep -q "${SERVICE_NAME}.service"
}

select_python() {
  local candidate version
  for candidate in python3.12 python3; do
    if command -v "$candidate" >/dev/null 2>&1 &&
      "$candidate" -c 'import sys; raise SystemExit(0 if sys.version_info >= (3,12) else 1)'; then
      version="$("$candidate" -c 'import sys; print("%d.%d" % sys.version_info[:2])')"
      PYTHON_BIN="$(command -v "$candidate")"
      info "Python $version selected."
      return 0
    fi
  done
  die "Python 3.12 or newer is required."
  return 1
}

install_packages() {
  command -v apt-get >/dev/null 2>&1 || {
    die "This installer currently supports Debian and Ubuntu only."
    return 1
  }
  log "Installing system prerequisites..."
  apt-get update
  DEBIAN_FRONTEND=noninteractive apt-get install -y git python3 python3-venv python3-pip
}

write_service() {
  cat >"/etc/systemd/system/${SERVICE_NAME}.service" <<UNIT
[Unit]
Description=GitHub Downloader Telegram Bot
Wants=network-online.target
After=network-online.target

[Service]
Type=simple
User=${SERVICE_USER}
Group=${SERVICE_GROUP}
WorkingDirectory=${INSTALL_DIR}
EnvironmentFile=${INSTALL_DIR}/.env
ExecStart=${INSTALL_DIR}/.venv/bin/python ${INSTALL_DIR}/bot.py
Restart=on-failure
RestartSec=5
TimeoutStopSec=310
KillSignal=SIGTERM
NoNewPrivileges=true
PrivateTmp=true
ProtectSystem=full
ProtectHome=true
ReadWritePaths=${INSTALL_DIR}/data ${INSTALL_DIR}/downloads

[Install]
WantedBy=multi-user.target
UNIT
  chmod 644 "/etc/systemd/system/${SERVICE_NAME}.service"
}

configure_env() {
  local token github_token previous_umask
  if [[ -f "${INSTALL_DIR}/.env" ]]; then
    info "Existing .env file found; current settings will be preserved."
    chmod 600 "${INSTALL_DIR}/.env"
    chown "${SERVICE_USER}:${SERVICE_GROUP}" "${INSTALL_DIR}/.env"
    return 0
  fi

  printf '\n%sBot configuration%s\n' "$C_BOLD" "$C_RESET"
  read -r -s -p "Telegram bot token: " token
  printf '\n'
  [[ -n "$token" ]] || { die "The Telegram bot token cannot be empty."; return 1; }
  read -r -s -p "GitHub token (optional, press Enter to skip): " github_token
  printf '\n'

  previous_umask="$(umask)"
  umask 077
  cat >"${INSTALL_DIR}/.env" <<ENV
BOT_TOKEN=$token
GITHUB_TOKEN=$github_token
USE_LOCAL_BOT_API=false
LOCAL_BOT_API_URL=http://127.0.0.1:8081
MAX_CONCURRENT_JOBS=1
MAX_QUEUE_SIZE=100
MAX_DOWNLOAD_MB=49
ENV
  umask "$previous_umask"
  chown "${SERVICE_USER}:${SERVICE_GROUP}" "${INSTALL_DIR}/.env"
  chmod 600 "${INSTALL_DIR}/.env"
  unset token github_token
}

prepare_python_environment() {
  select_python || return 1
  [[ -x "${INSTALL_DIR}/.venv/bin/python" ]] ||
    "$PYTHON_BIN" -m venv "${INSTALL_DIR}/.venv"
  "${INSTALL_DIR}/.venv/bin/python" -m pip install --upgrade pip
  "${INSTALL_DIR}/.venv/bin/python" -m pip install -e "$INSTALL_DIR"
  chmod -R a+rX,u+w,go-w "${INSTALL_DIR}/.venv"
}

fix_permissions() {
  chown -R root:"$SERVICE_GROUP" "$INSTALL_DIR"
  chown "${SERVICE_USER}:${SERVICE_GROUP}" "${INSTALL_DIR}/.env"
  chown -R "${SERVICE_USER}:${SERVICE_GROUP}" "${INSTALL_DIR}/data" "${INSTALL_DIR}/downloads"
  chmod 750 "$INSTALL_DIR" "${INSTALL_DIR}/data" "${INSTALL_DIR}/downloads"
  chmod 600 "${INSTALL_DIR}/.env"
  if [[ -d "$INSTALL_DIR/data/telegram-bot-api" ]]; then
    chown -R 101:101 "$INSTALL_DIR/data/telegram-bot-api"
  fi
}

install_app() {
  need_root || return 1
  safe_install_path || return 1
  [[ -f "${SOURCE_DIR}/bot.py" && -f "${SOURCE_DIR}/pyproject.toml" ]] || {
    die "Project files were not found. Run this script from the project checkout."
    return 1
  }

  install_packages || return 1
  select_python || return 1

  if ! id "$SERVICE_USER" >/dev/null 2>&1; then
    log "Creating the dedicated service account..."
    useradd --system --user-group --home-dir "$INSTALL_DIR" --no-create-home --shell /usr/sbin/nologin "$SERVICE_USER"
  fi

  install -d -o root -g "$SERVICE_GROUP" -m 750 "$INSTALL_DIR"
  install -d -o "$SERVICE_USER" -g "$SERVICE_GROUP" -m 750 "$INSTALL_DIR/data" "$INSTALL_DIR/downloads"
  configure_env || return 1

  log "Preparing the Python environment and installing the application..."
  prepare_python_environment || return 1
  fix_permissions

  write_service
  systemctl daemon-reload
  systemctl enable "$SERVICE_NAME"

  if confirm "Installation is complete. Start the bot now?"; then
    systemctl restart "$SERVICE_NAME"
    systemctl --no-pager --full status "$SERVICE_NAME" || true
  else
    log "Installation completed. You can start the service from this menu later."
  fi
}

update_app() {
  local branch current_branch remote_url before_sha after_sha
  need_root || return 1
  safe_install_path || return 1

  command -v git >/dev/null 2>&1 || { die "Git is not installed."; return 1; }
  [[ -d "${INSTALL_DIR}/.git" ]] || {
    die "This directory is not a Git checkout. Update cannot continue."
    return 1
  }
  [[ -x "${INSTALL_DIR}/.venv/bin/python" ]] || {
    die "The virtual environment was not found. Install the bot first."
    return 1
  }
  service_installed || {
    die "The system service is not installed. Install the bot first."
    return 1
  }

  current_branch="$(git_cmd branch --show-current)"
  [[ "$current_branch" == "main" ]] || {
    die "This installer manages the production main branch only. Current branch: ${current_branch:-detached}."
    return 1
  }
  git_cmd check-ref-format --branch "$current_branch" >/dev/null || {
    die "The current branch name is invalid."
    return 1
  }
  remote_url="$(git_cmd remote get-url origin 2>/dev/null)" || {
    die "The origin Git remote is not configured."
    return 1
  }

  if [[ -n "$(git_cmd status --porcelain)" ]]; then
    warn "Local changes or untracked files were detected."
    info "For safety, the updater will not overwrite local work."
    info "Commit or back up those changes, then run Update again."
    return 1
  fi

  printf '\n%sUpdate preview%s\n' "$C_BOLD" "$C_RESET"
  info "Repository: $remote_url"
  info "Branch: $current_branch"
  info "Configuration, database and downloaded files will be preserved."

  confirm "Continue with the update?" || return 0

  before_sha="$(git_cmd rev-parse HEAD)"
  log "Checking the remote repository..."
  git_cmd fetch --prune origin "$current_branch" || {
    die "Could not fetch updates from origin."
    return 1
  }

  git_cmd show-ref --verify --quiet "refs/remotes/origin/$current_branch" || {
    die "The remote branch origin/$current_branch was not found."
    return 1
  }

  if git_cmd merge-base --is-ancestor HEAD "origin/$current_branch"; then
    :
  else
    die "The local branch has diverged from origin/$current_branch. No files were changed."
    return 1
  fi

  after_sha="$(git_cmd rev-parse "origin/$current_branch")"
  if [[ "$before_sha" == "$after_sha" ]]; then
    log "The bot is already up to date."
    return 0
  fi

  info "New revision: ${after_sha:0:12}"
  git_cmd merge --ff-only "origin/$current_branch" || {
    die "Fast-forward update failed. The working tree was not reset."
    return 1
  }

  log "Installing updated application dependencies..."
  if ! prepare_python_environment; then
    die "The source was updated, but dependency installation failed. Review the error before restarting."
    return 1
  fi

  fix_permissions
  write_service
  systemctl daemon-reload

  log "Restarting the bot service..."
  systemctl restart "$SERVICE_NAME"
  sleep 2
  if systemctl is-active --quiet "$SERVICE_NAME"; then
    log "Update completed successfully. The bot service is running."
    info "Updated revision: $(git_cmd rev-parse --short HEAD)"
  else
    warn "The update was applied, but the service is not active."
    systemctl --no-pager --full status "$SERVICE_NAME" || true
    return 1
  fi
}


LOCAL_API_CONTAINER="github-downloader-telegram-api"
LOCAL_API_IMAGE="aiogram/telegram-bot-api:latest"
LOCAL_API_URL="http://127.0.0.1:8081"
LOCAL_API_ENV_DIR="/etc/github-downloader-bot"
LOCAL_API_ENV_FILE="$LOCAL_API_ENV_DIR/telegram-api.env"

local_api_enabled() {
  grep -Eiq '^[[:space:]]*USE_LOCAL_BOT_API[[:space:]]*=[[:space:]]*(true|1|yes|on)[[:space:]]*$' "$INSTALL_DIR/.env" 2>/dev/null
}

install_docker_engine() {
  if ! command -v docker >/dev/null 2>&1; then
    command -v apt-get >/dev/null 2>&1 || {
      die "Docker auto-install currently supports Debian and Ubuntu only."
      return 1
    }
    log "Installing Docker Engine..."
    apt-get update
    DEBIAN_FRONTEND=noninteractive apt-get install -y docker.io
  fi
  systemctl enable --now docker
  docker info >/dev/null 2>&1 || {
    die "Docker Engine is installed but the daemon is not available."
    return 1
  }
}

read_bot_token() {
  python3 - "$INSTALL_DIR/.env" <<'PY'
import sys
from pathlib import Path
for raw in Path(sys.argv[1]).read_text().splitlines():
    line = raw.strip()
    if line.startswith("BOT_TOKEN="):
        value = line.split("=", 1)[1].strip().strip('"').strip("'")
        if value:
            print(value)
            raise SystemExit(0)
raise SystemExit("BOT_TOKEN is missing from .env")
PY
}

write_local_api_settings() {
  python3 - "$INSTALL_DIR/.env" "$LOCAL_API_URL" "$1" <<'PY'
import os
import sys
import tempfile
from pathlib import Path

path = Path(sys.argv[1])
updates = {
    "USE_LOCAL_BOT_API": "true",
    "LOCAL_BOT_API_URL": sys.argv[2],
    "MAX_DOWNLOAD_MB": sys.argv[3],
}
lines = path.read_text().splitlines()
seen = set()
result = []
for line in lines:
    key = line.split("=", 1)[0].strip() if "=" in line else ""
    if key in updates:
        result.append(f"{key}={updates[key]}")
        seen.add(key)
    else:
        result.append(line)
for key, value in updates.items():
    if key not in seen:
        result.append(f"{key}={value}")
fd, temporary = tempfile.mkstemp(dir=path.parent, prefix=".env.")
try:
    with os.fdopen(fd, "w") as stream:
        stream.write("\n".join(result) + "\n")
        stream.flush()
        os.fsync(stream.fileno())
    os.chmod(temporary, 0o600)
    os.replace(temporary, path)
finally:
    if os.path.exists(temporary):
        os.unlink(temporary)
PY
  chown "$SERVICE_USER:$SERVICE_GROUP" "$INSTALL_DIR/.env"
  chmod 600 "$INSTALL_DIR/.env"
}

telegram_api_request() {
  local mode="$1"
  python3 - "$INSTALL_DIR/.env" "$LOCAL_API_URL" "$mode" <<'PY'
import json
import sys
import time
import urllib.request
from pathlib import Path

env_path = Path(sys.argv[1])
base_url = sys.argv[2].rstrip("/")
mode = sys.argv[3]
token = ""
for raw in env_path.read_text().splitlines():
    line = raw.strip()
    if line.startswith("BOT_TOKEN="):
        token = line.split("=", 1)[1].strip().strip('"').strip("'")
        break
if not token:
    raise SystemExit("BOT_TOKEN is missing from .env")

def call(url):
    request = urllib.request.Request(url, data=b"", method="POST")
    with urllib.request.urlopen(request, timeout=15) as response:
        payload = json.loads(response.read().decode("utf-8"))
    if not payload.get("ok"):
        raise RuntimeError(payload.get("description", "Telegram API request failed"))
    return payload["result"]

if mode == "cloud-logout":
    print("Logging the bot out from the official Telegram Bot API...")
    call(f"https://api.telegram.org/bot{token}/logOut")
    print("Official Bot API logout succeeded.")
elif mode == "local-check":
    print("Checking the local Telegram Bot API endpoint...")
    last_error = None
    for attempt in range(1, 31):
        try:
            result = call(f"{base_url}/bot{token}/getMe")
            print(f"Local API is ready for @{result.get('username', 'unknown')}.")
            break
        except Exception as exc:
            last_error = exc
            time.sleep(2)
    else:
        raise SystemExit(f"Local API did not become ready: {type(last_error).__name__}: {last_error}")
else:
    raise SystemExit("Unknown Telegram API operation.")
PY
}

start_local_api_container() {
  install -d -m 750 "$INSTALL_DIR/data/telegram-bot-api"
  chown 101:101 "$INSTALL_DIR/data/telegram-bot-api"
  docker rm -f "$LOCAL_API_CONTAINER" >/dev/null 2>&1 || true
  docker run -d \
    --name "$LOCAL_API_CONTAINER" \
    --restart unless-stopped \
    --publish 127.0.0.1:8081:8081 \
    --env-file "$LOCAL_API_ENV_FILE" \
    --env TELEGRAM_LOCAL=1 \
    --volume "$INSTALL_DIR/data/telegram-bot-api:/var/lib/telegram-bot-api" \
    "$LOCAL_API_IMAGE"
}

local_api_setup() {
  local api_id api_hash mode max_mb
  need_root || return 1
  safe_install_path || return 1
  service_installed || {
    die "Install the bot before configuring the local Telegram API."
    return 1
  }
  [[ -f "$INSTALL_DIR/.env" ]] || {
    die "The bot .env file was not found. Install and configure the bot first."
    return 1
  }
  read_bot_token >/dev/null || {
    die "BOT_TOKEN is missing. Configure the bot before enabling the local API."
    return 1
  }

  printf '\n%sLocal Telegram Bot API setup%s\n' "$C_BOLD" "$C_RESET"
  info "Create or view your Telegram API credentials at https://my.telegram.org/apps"
  info "The API ID and API Hash are different from your bot token."
  read -r -p "Telegram API ID: " api_id
  [[ "$api_id" =~ ^[0-9]+$ ]] || {
    die "The API ID must contain digits only."
    return 1
  }
  read -r -s -p "Telegram API Hash: " api_hash
  printf '\n'
  [[ "$api_hash" =~ ^[A-Fa-f0-9]{32}$ ]] || {
    die "The API Hash must be exactly 32 hexadecimal characters."
    return 1
  }
  info "The bot checks free disk space before each download; 2000 MB requires more than 2 GB free."
  read -r -p "Maximum GitHub file size in MB [2000] (1-2000): " max_mb
  max_mb="${max_mb:-2000}"
  [[ "$max_mb" =~ ^[0-9]+$ ]] && (( max_mb >= 1 && max_mb <= 2000 )) || {
    die "The maximum file size must be between 1 and 2000 MB."
    return 1
  }

  install_docker_engine || return 1
  log "Downloading the Telegram Bot API server image..."
  docker pull "$LOCAL_API_IMAGE" || {
    die "Could not download the Telegram Bot API image."
    return 1
  }

  install -d -o root -g root -m 700 "$LOCAL_API_ENV_DIR"
  umask 077
  cat >"$LOCAL_API_ENV_FILE" <<ENV
TELEGRAM_API_ID=$api_id
TELEGRAM_API_HASH=$api_hash
ENV
  chmod 600 "$LOCAL_API_ENV_FILE"
  chown root:root "$LOCAL_API_ENV_FILE"
  unset api_hash

  mode="cloud"
  if local_api_enabled; then
    mode="local"
  fi

  log "Stopping the bot before changing its Telegram API endpoint..."
  systemctl stop "$SERVICE_NAME"

  if ! start_local_api_container; then
    die "Could not start the local Telegram API container."
    if [[ "$mode" == "cloud" ]]; then systemctl start "$SERVICE_NAME" || true; fi
    return 1
  fi

  if [[ "$mode" == "cloud" ]]; then
    warn "Telegram requires a successful logOut call before switching from the official API to a local server."
    if ! telegram_api_request "cloud-logout"; then
      die "Cloud API logout failed. The bot remains stopped and its .env configuration is unchanged."
      return 1
    fi
  fi

  write_local_api_settings "$max_mb"

  if ! telegram_api_request "local-check"; then
    warn "Local API configuration was saved, but its connection test failed. The bot remains stopped; inspect Local API logs and retry setup."
    return 1
  fi

  log "Starting the bot with the local Telegram API..."
  systemctl restart "$SERVICE_NAME"
  sleep 3
  if systemctl is-active --quiet "$SERVICE_NAME"; then
    log "Local Telegram Bot API is connected and the bot service is running."
    info "Endpoint: $LOCAL_API_URL (bound to localhost only)"
  else
    warn "The local API is ready, but the bot service did not become active."
    systemctl --no-pager --full status "$SERVICE_NAME" || true
    return 1
  fi
}

local_api_status() {
  if ! command -v docker >/dev/null 2>&1; then
    warn "Docker is not installed; the local Telegram API has not been set up."
    return 0
  fi
  if docker container inspect "$LOCAL_API_CONTAINER" >/dev/null 2>&1; then
    docker ps -a --filter "name=^/$LOCAL_API_CONTAINER$" --format "table {{.Names}}\t{{.Status}}\t{{.Ports}}"
  else
    warn "The local Telegram API container was not found."
  fi
  if local_api_enabled; then
    info "Bot configuration: local Telegram API enabled."
  else
    info "Bot configuration: official Telegram cloud API."
  fi
}

local_api_logs() {
  command -v docker >/dev/null 2>&1 || { die "Docker is not installed."; return 1; }
  docker logs --tail 100 "$LOCAL_API_CONTAINER" 2>&1 || true
}

local_api_menu() {
  local choice
  while true; do
    clear 2>/dev/null || true
    printf '\n%s  LOCAL TELEGRAM BOT API%s\n' "$C_BOLD" "$C_RESET"
    printf '%s\n' \
      "  1) Install and connect local API (automatic setup)" \
      "  2) Local API status" \
      "  3) View local API logs" \
      "  0) Back"
    printf '\n'
    read -r -p "Select an option: " choice || return
    case "$choice" in
      1) local_api_setup; pause ;;
      2) local_api_status; pause ;;
      3) local_api_logs; pause ;;
      0) return ;;
      *) warn "Invalid option."; pause ;;
    esac
  done
}

show_status() {
  if service_installed; then
    systemctl --no-pager --full status "$SERVICE_NAME" || true
  else
    warn "The service has not been installed yet."
  fi
}

start_service() {
  need_root || return 1
  service_installed || { die "Install the bot first."; return 1; }
  systemctl start "$SERVICE_NAME" && log "Start request sent."
}

stop_service() {
  need_root || return 1
  service_installed || { die "The service is not installed."; return 1; }
  systemctl stop "$SERVICE_NAME" && log "Service stopped."
}

restart_service() {
  need_root || return 1
  service_installed || { die "The service is not installed."; return 1; }
  systemctl restart "$SERVICE_NAME" && log "Service restart requested."
}

logs_menu() {
  local choice lines
  while true; do
    clear 2>/dev/null || true
    printf '\n%s  SERVICE LOGS%s\n' "$C_BOLD" "$C_RESET"
    printf '%s\n' "  1) Show the last 100 lines" "  2) Show a custom number of lines" "  3) Follow live logs" "  0) Back"
    printf '\n'
    read -r -p "Select an option: " choice || return
    case "$choice" in
      1) journalctl -u "$SERVICE_NAME" -n 100 --no-pager || true; pause ;;
      2)
        read -r -p "Number of lines: " lines
        if [[ "$lines" =~ ^[1-9][0-9]*$ ]]; then
          journalctl -u "$SERVICE_NAME" -n "$lines" --no-pager || true
        else
          warn "Please enter a valid positive number."
        fi
        pause
        ;;
      3)
        printf 'Press Ctrl+C to stop following the logs.\n'
        journalctl -u "$SERVICE_NAME" -f || true
        ;;
      0) return ;;
      *) warn "Invalid option."; pause ;;
    esac
  done
}

uninstall_app() {
  local mode="$1" phrase
  need_root || return 1
  safe_install_path || return 1

  if [[ "$mode" == "full" ]]; then
    warn "This permanently deletes the source code, service, virtual environment, .env, database, downloads and the entire installation directory."
    confirm "Are you sure you want to permanently remove everything?" || return 0
    read -r -p "Type DELETE to confirm: " phrase
    [[ "$phrase" == "DELETE" ]] || { die "Confirmation did not match. Nothing was deleted."; return 1; }
  else
    warn "The service and application code will be removed. The data, downloads and .env files will be kept."
    confirm "Continue with the removal?" || return 0
  fi

  systemctl disable --now "$SERVICE_NAME" 2>/dev/null || true
  rm -f "/etc/systemd/system/${SERVICE_NAME}.service"
  systemctl daemon-reload
  systemctl reset-failed "$SERVICE_NAME" 2>/dev/null || true
  rm -rf -- "${INSTALL_DIR}/.venv"

  if [[ "$mode" == "full" ]]; then
    if command -v docker >/dev/null 2>&1; then
      docker rm -f "$LOCAL_API_CONTAINER" >/dev/null 2>&1 || true
    fi
    rm -rf -- "$LOCAL_API_ENV_DIR"
    rm -rf -- "$INSTALL_DIR"
  elif [[ -d "$INSTALL_DIR" ]]; then
    find "$INSTALL_DIR" -mindepth 1 -maxdepth 1 \
      ! -name data ! -name downloads ! -name .env -exec rm -rf -- {} +
  fi

  if id "$SERVICE_USER" >/dev/null 2>&1; then
    userdel "$SERVICE_USER" 2>/dev/null || true
  fi
  log "Application removal completed."
  info "Previous journal entries are retained; logs from other services are not affected."
}

uninstall_menu() {
  local choice
  clear 2>/dev/null || true
  printf '\n%s  REMOVE BOT%s\n' "$C_BOLD" "$C_RESET"
  printf '%s\n' "  1) Remove application and keep data, downloads and settings" "  2) Completely remove all project files and data" "  0) Back"
  printf '\n'
  read -r -p "Select an option: " choice || return
  case "$choice" in
    1) uninstall_app safe ;;
    2) uninstall_app full ;;
    0) return ;;
    *) warn "Invalid option."; pause ;;
  esac
}

draw_header() {
  clear 2>/dev/null || true
  printf '\n'
  printf '%s  ╭──────────────────────────────────────────────────────╮%s\n' "$C_BLUE" "$C_RESET"
  printf '%s  │%s  %sGITHUB DOWNLOADER BOT%s  %sManager v%s%s             %s│%s\n' "$C_BLUE" "$C_RESET" "$C_BOLD" "$C_RESET" "$C_DIM" "$VERSION" "$C_RESET" "$C_BLUE" "$C_RESET"
  printf '%s  ╰──────────────────────────────────────────────────────╯%s\n' "$C_BLUE" "$C_RESET"
  printf '  %sProject:%s %s\n' "$C_DIM" "$C_RESET" "$INSTALL_DIR"
  if service_installed; then
    if systemctl is-active --quiet "$SERVICE_NAME"; then
      printf '  %s●%s Service: %sACTIVE%s\n' "$C_GREEN" "$C_RESET" "$C_GREEN" "$C_RESET"
    else
      printf '  %s●%s Service: %sINACTIVE%s\n' "$C_RED" "$C_RESET" "$C_RED" "$C_RESET"
    fi
  else
    printf '  %s●%s Service: %sNOT INSTALLED%s\n' "$C_YELLOW" "$C_RESET" "$C_YELLOW" "$C_RESET"
  fi
  printf '\n'
}

main_menu() {
  local choice
  while true; do
    draw_header
    printf '  %sAPPLICATION%s\n' "$C_DIM" "$C_RESET"
    printf '  %s 1 %s  Install bot\n' "$C_CYAN" "$C_RESET"
    printf '  %s 2 %s  Update bot\n' "$C_CYAN" "$C_RESET"
    printf '  %s 3 %s  Service status\n' "$C_CYAN" "$C_RESET"
    printf '  %s 4 %s  Start service\n' "$C_CYAN" "$C_RESET"
    printf '  %s 5 %s  Stop service\n' "$C_CYAN" "$C_RESET"
    printf '  %s 6 %s  Restart service\n' "$C_CYAN" "$C_RESET"
    printf '  %s 9 %s  Local Telegram Bot API\n' "$C_CYAN" "$C_RESET"
    printf '\n  %sMAINTENANCE%s\n' "$C_DIM" "$C_RESET"
    printf '  %s 7 %s  View and manage logs\n' "$C_CYAN" "$C_RESET"
    printf '  %s 8 %s  Uninstall bot\n' "$C_CYAN" "$C_RESET"
    printf '  %s 0 %s  Exit\n' "$C_CYAN" "$C_RESET"
    printf '\n'
    read -r -p "  Select an option: " choice || break
    case "$choice" in
      1) install_app; pause ;;
      2) update_app; pause ;;
      3) show_status; pause ;;
      4) start_service; pause ;;
      5) stop_service; pause ;;
      6) restart_service; pause ;;
      9) local_api_menu ;;
      7) logs_menu ;;
      8) uninstall_menu; pause ;;
      0) printf '\nGoodbye.\n'; break ;;
      *) warn "Invalid option. Please choose a number from the menu."; pause ;;
    esac
  done
}

main_menu

# Embedded management menu

SERVICE_NAME="github-downloader-bot"
SERVICE_USER="githubbot"
SERVICE_GROUP="githubbot"
SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"
SOURCE_DIR="$SCRIPT_DIR"
INSTALL_DIR="$SOURCE_DIR"
PYTHON_BIN=""
VERSION="2.1.0"

# Terminal styling (automatically disabled when output is not interactive).
if [[ -t 1 && -z "${NO_COLOR:-}" ]]; then
  C_RESET=$'\033[0m'
  C_BOLD=$'\033[1m'
  C_DIM=$'\033[2m'
  C_BLUE=$'\033[38;5;75m'
  C_CYAN=$'\033[38;5;80m'
  C_GREEN=$'\033[38;5;78m'
  C_YELLOW=$'\033[38;5;221m'
  C_RED=$'\033[38;5;203m'
  C_WHITE=$'\033[38;5;255m'
else
  C_RESET="" C_BOLD="" C_DIM="" C_BLUE="" C_CYAN=""
  C_GREEN="" C_YELLOW="" C_RED="" C_WHITE=""
fi

log()  { printf '\n%s[+]%s %s\n' "$C_GREEN" "$C_RESET" "$*"; }
info() { printf '%s[i]%s %s\n' "$C_CYAN" "$C_RESET" "$*"; }
warn() { printf '\n%s[!]%s %s\n' "$C_YELLOW" "$C_RESET" "$*" >&2; }
die()  { printf '\n%s[x]%s %s\n' "$C_RED" "$C_RESET" "$*" >&2; }
pause() { printf '\n%sPress Enter to continue...%s' "$C_DIM" "$C_RESET"; read -r _ || true; }
prompt() { printf '%s%s%s' "$C_CYAN" "$1" "$C_RESET"; }

need_root() {
  if [[ "$EUID" -ne 0 ]]; then
    die "Run this operation as root: sudo bash scripts/manage.sh"
    return 1
  fi
}

confirm() {
  local answer
  read -r -p "$1 [y/N]: " answer
  [[ "${answer,,}" == "y" || "${answer,,}" == "yes" ]]
}

safe_install_path() {
  # The systemd service uses ProtectHome=true; installation must stay in /opt.
  if [[ "$INSTALL_DIR" != /opt/* || "$INSTALL_DIR" == /opt ]]; then
    die "The installation directory must be inside /opt. Current path: $INSTALL_DIR"
    return 1
  fi
  if [[ "$INSTALL_DIR" != "$SOURCE_DIR" || "$INSTALL_DIR" == / || -L "$INSTALL_DIR" ]]; then
    die "Run this script from its original checkout directory. Symlinked paths are not supported."
    return 1
  fi
}

git_cmd() {
  git -c "safe.directory=$INSTALL_DIR" -C "$INSTALL_DIR" "$@"
}

service_installed() {
  [[ -f "/etc/systemd/system/${SERVICE_NAME}.service" ]] ||
    systemctl list-unit-files "${SERVICE_NAME}.service" --no-legend 2>/dev/null |
      grep -q "${SERVICE_NAME}.service"
}

select_python() {
  local candidate version
  for candidate in python3.12 python3; do
    if command -v "$candidate" >/dev/null 2>&1 &&
      "$candidate" -c 'import sys; raise SystemExit(0 if sys.version_info >= (3,12) else 1)'; then
      version="$("$candidate" -c 'import sys; print("%d.%d" % sys.version_info[:2])')"
      PYTHON_BIN="$(command -v "$candidate")"
      info "Python $version selected."
      return 0
    fi
  done
  die "Python 3.12 or newer is required."
  return 1
}

install_packages() {
  command -v apt-get >/dev/null 2>&1 || {
    die "This installer currently supports Debian and Ubuntu only."
    return 1
  }
  log "Installing system prerequisites..."
  apt-get update
  DEBIAN_FRONTEND=noninteractive apt-get install -y git python3 python3-venv python3-pip
}

write_service() {
  cat >"/etc/systemd/system/${SERVICE_NAME}.service" <<UNIT
[Unit]
Description=GitHub Downloader Telegram Bot
Wants=network-online.target
After=network-online.target

[Service]
Type=simple
User=${SERVICE_USER}
Group=${SERVICE_GROUP}
WorkingDirectory=${INSTALL_DIR}
EnvironmentFile=${INSTALL_DIR}/.env
ExecStart=${INSTALL_DIR}/.venv/bin/python ${INSTALL_DIR}/bot.py
Restart=on-failure
RestartSec=5
TimeoutStopSec=310
KillSignal=SIGTERM
NoNewPrivileges=true
PrivateTmp=true
ProtectSystem=full
ProtectHome=true
ReadWritePaths=${INSTALL_DIR}/data ${INSTALL_DIR}/downloads

[Install]
WantedBy=multi-user.target
UNIT
  chmod 644 "/etc/systemd/system/${SERVICE_NAME}.service"
}

configure_env() {
  local token github_token previous_umask
  if [[ -f "${INSTALL_DIR}/.env" ]]; then
    info "Existing .env file found; current settings will be preserved."
    chmod 600 "${INSTALL_DIR}/.env"
    chown "${SERVICE_USER}:${SERVICE_GROUP}" "${INSTALL_DIR}/.env"
    return 0
  fi

  printf '\n%sBot configuration%s\n' "$C_BOLD" "$C_RESET"
  read -r -s -p "Telegram bot token: " token
  printf '\n'
  [[ -n "$token" ]] || { die "The Telegram bot token cannot be empty."; return 1; }
  read -r -s -p "GitHub token (optional, press Enter to skip): " github_token
  printf '\n'

  previous_umask="$(umask)"
  umask 077
  cat >"${INSTALL_DIR}/.env" <<ENV
BOT_TOKEN=$token
GITHUB_TOKEN=$github_token
USE_LOCAL_BOT_API=false
LOCAL_BOT_API_URL=http://127.0.0.1:8081
MAX_CONCURRENT_JOBS=1
MAX_QUEUE_SIZE=100
MAX_DOWNLOAD_MB=49
ENV
  umask "$previous_umask"
  chown "${SERVICE_USER}:${SERVICE_GROUP}" "${INSTALL_DIR}/.env"
  chmod 600 "${INSTALL_DIR}/.env"
  unset token github_token
}

prepare_python_environment() {
  select_python || return 1
  [[ -x "${INSTALL_DIR}/.venv/bin/python" ]] ||
    "$PYTHON_BIN" -m venv "${INSTALL_DIR}/.venv"
  "${INSTALL_DIR}/.venv/bin/python" -m pip install --upgrade pip
  "${INSTALL_DIR}/.venv/bin/python" -m pip install -e "$INSTALL_DIR"
  chmod -R a+rX,u+w,go-w "${INSTALL_DIR}/.venv"
}

fix_permissions() {
  chown -R root:"$SERVICE_GROUP" "$INSTALL_DIR"
  chown "${SERVICE_USER}:${SERVICE_GROUP}" "${INSTALL_DIR}/.env"
  chown -R "${SERVICE_USER}:${SERVICE_GROUP}" "${INSTALL_DIR}/data" "${INSTALL_DIR}/downloads"
  chmod 750 "$INSTALL_DIR" "${INSTALL_DIR}/data" "${INSTALL_DIR}/downloads"
  chmod 600 "${INSTALL_DIR}/.env"
  if [[ -d "$INSTALL_DIR/data/telegram-bot-api" ]]; then
    chown -R 101:101 "$INSTALL_DIR/data/telegram-bot-api"
  fi
}

install_app() {
  need_root || return 1
  safe_install_path || return 1
  [[ -f "${SOURCE_DIR}/bot.py" && -f "${SOURCE_DIR}/pyproject.toml" ]] || {
    die "Project files were not found. Run this script from the project checkout."
    return 1
  }

  install_packages || return 1
  select_python || return 1

  if ! id "$SERVICE_USER" >/dev/null 2>&1; then
    log "Creating the dedicated service account..."
    useradd --system --user-group --home-dir "$INSTALL_DIR" --no-create-home --shell /usr/sbin/nologin "$SERVICE_USER"
  fi

  install -d -o root -g "$SERVICE_GROUP" -m 750 "$INSTALL_DIR"
  install -d -o "$SERVICE_USER" -g "$SERVICE_GROUP" -m 750 "$INSTALL_DIR/data" "$INSTALL_DIR/downloads"
  configure_env || return 1

  log "Preparing the Python environment and installing the application..."
  prepare_python_environment || return 1
  fix_permissions

  write_service
  systemctl daemon-reload
  systemctl enable "$SERVICE_NAME"

  if confirm "Installation is complete. Start the bot now?"; then
    systemctl restart "$SERVICE_NAME"
    systemctl --no-pager --full status "$SERVICE_NAME" || true
  else
    log "Installation completed. You can start the service from this menu later."
  fi
}

update_app() {
  local branch current_branch remote_url before_sha after_sha
  need_root || return 1
  safe_install_path || return 1

  command -v git >/dev/null 2>&1 || { die "Git is not installed."; return 1; }
  [[ -d "${INSTALL_DIR}/.git" ]] || {
    die "This directory is not a Git checkout. Update cannot continue."
    return 1
  }
  [[ -x "${INSTALL_DIR}/.venv/bin/python" ]] || {
    die "The virtual environment was not found. Install the bot first."
    return 1
  }
  service_installed || {
    die "The system service is not installed. Install the bot first."
    return 1
  }

  current_branch="$(git_cmd branch --show-current)"
  [[ "$current_branch" == "main" ]] || {
    die "This installer manages the production main branch only. Current branch: ${current_branch:-detached}."
    return 1
  }
  git_cmd check-ref-format --branch "$current_branch" >/dev/null || {
    die "The current branch name is invalid."
    return 1
  }
  remote_url="$(git_cmd remote get-url origin 2>/dev/null)" || {
    die "The origin Git remote is not configured."
    return 1
  }

  if [[ -n "$(git_cmd status --porcelain)" ]]; then
    warn "Local changes or untracked files were detected."
    info "For safety, the updater will not overwrite local work."
    info "Commit or back up those changes, then run Update again."
    return 1
  fi

  printf '\n%sUpdate preview%s\n' "$C_BOLD" "$C_RESET"
  info "Repository: $remote_url"
  info "Branch: $current_branch"
  info "Configuration, database and downloaded files will be preserved."

  confirm "Continue with the update?" || return 0

  before_sha="$(git_cmd rev-parse HEAD)"
  log "Checking the remote repository..."
  git_cmd fetch --prune origin "$current_branch" || {
    die "Could not fetch updates from origin."
    return 1
  }

  git_cmd show-ref --verify --quiet "refs/remotes/origin/$current_branch" || {
    die "The remote branch origin/$current_branch was not found."
    return 1
  }

  if git_cmd merge-base --is-ancestor HEAD "origin/$current_branch"; then
    :
  else
    die "The local branch has diverged from origin/$current_branch. No files were changed."
    return 1
  fi

  after_sha="$(git_cmd rev-parse "origin/$current_branch")"
  if [[ "$before_sha" == "$after_sha" ]]; then
    log "The bot is already up to date."
    return 0
  fi

  info "New revision: ${after_sha:0:12}"
  git_cmd merge --ff-only "origin/$current_branch" || {
    die "Fast-forward update failed. The working tree was not reset."
    return 1
  }

  log "Installing updated application dependencies..."
  if ! prepare_python_environment; then
    die "The source was updated, but dependency installation failed. Review the error before restarting."
    return 1
  fi

  fix_permissions
  write_service
  systemctl daemon-reload

  log "Restarting the bot service..."
  systemctl restart "$SERVICE_NAME"
  sleep 2
  if systemctl is-active --quiet "$SERVICE_NAME"; then
    log "Update completed successfully. The bot service is running."
    info "Updated revision: $(git_cmd rev-parse --short HEAD)"
  else
    warn "The update was applied, but the service is not active."
    systemctl --no-pager --full status "$SERVICE_NAME" || true
    return 1
  fi
}


LOCAL_API_CONTAINER="github-downloader-telegram-api"
LOCAL_API_IMAGE="aiogram/telegram-bot-api:latest"
LOCAL_API_URL="http://127.0.0.1:8081"
LOCAL_API_ENV_DIR="/etc/github-downloader-bot"
LOCAL_API_ENV_FILE="$LOCAL_API_ENV_DIR/telegram-api.env"

local_api_enabled() {
  grep -Eiq '^[[:space:]]*USE_LOCAL_BOT_API[[:space:]]*=[[:space:]]*(true|1|yes|on)[[:space:]]*$' "$INSTALL_DIR/.env" 2>/dev/null
}

install_docker_engine() {
  if ! command -v docker >/dev/null 2>&1; then
    command -v apt-get >/dev/null 2>&1 || {
      die "Docker auto-install currently supports Debian and Ubuntu only."
      return 1
    }
    log "Installing Docker Engine..."
    apt-get update
    DEBIAN_FRONTEND=noninteractive apt-get install -y docker.io
  fi
  systemctl enable --now docker
  docker info >/dev/null 2>&1 || {
    die "Docker Engine is installed but the daemon is not available."
    return 1
  }
}

read_bot_token() {
  python3 - "$INSTALL_DIR/.env" <<'PY'
import sys
from pathlib import Path
for raw in Path(sys.argv[1]).read_text().splitlines():
    line = raw.strip()
    if line.startswith("BOT_TOKEN="):
        value = line.split("=", 1)[1].strip().strip('"').strip("'")
        if value:
            print(value)
            raise SystemExit(0)
raise SystemExit("BOT_TOKEN is missing from .env")
PY
}

write_local_api_settings() {
  python3 - "$INSTALL_DIR/.env" "$LOCAL_API_URL" "$1" <<'PY'
import os
import sys
import tempfile
from pathlib import Path

path = Path(sys.argv[1])
updates = {
    "USE_LOCAL_BOT_API": "true",
    "LOCAL_BOT_API_URL": sys.argv[2],
    "MAX_DOWNLOAD_MB": sys.argv[3],
}
lines = path.read_text().splitlines()
seen = set()
result = []
for line in lines:
    key = line.split("=", 1)[0].strip() if "=" in line else ""
    if key in updates:
        result.append(f"{key}={updates[key]}")
        seen.add(key)
    else:
        result.append(line)
for key, value in updates.items():
    if key not in seen:
        result.append(f"{key}={value}")
fd, temporary = tempfile.mkstemp(dir=path.parent, prefix=".env.")
try:
    with os.fdopen(fd, "w") as stream:
        stream.write("\n".join(result) + "\n")
        stream.flush()
        os.fsync(stream.fileno())
    os.chmod(temporary, 0o600)
    os.replace(temporary, path)
finally:
    if os.path.exists(temporary):
        os.unlink(temporary)
PY
  chown "$SERVICE_USER:$SERVICE_GROUP" "$INSTALL_DIR/.env"
  chmod 600 "$INSTALL_DIR/.env"
}

telegram_api_request() {
  local mode="$1"
  python3 - "$INSTALL_DIR/.env" "$LOCAL_API_URL" "$mode" <<'PY'
import json
import sys
import time
import urllib.request
from pathlib import Path

env_path = Path(sys.argv[1])
base_url = sys.argv[2].rstrip("/")
mode = sys.argv[3]
token = ""
for raw in env_path.read_text().splitlines():
    line = raw.strip()
    if line.startswith("BOT_TOKEN="):
        token = line.split("=", 1)[1].strip().strip('"').strip("'")
        break
if not token:
    raise SystemExit("BOT_TOKEN is missing from .env")

def call(url):
    request = urllib.request.Request(url, data=b"", method="POST")
    with urllib.request.urlopen(request, timeout=15) as response:
        payload = json.loads(response.read().decode("utf-8"))
    if not payload.get("ok"):
        raise RuntimeError(payload.get("description", "Telegram API request failed"))
    return payload["result"]

if mode == "cloud-logout":
    print("Logging the bot out from the official Telegram Bot API...")
    call(f"https://api.telegram.org/bot{token}/logOut")
    print("Official Bot API logout succeeded.")
elif mode == "local-check":
    print("Checking the local Telegram Bot API endpoint...")
    last_error = None
    for attempt in range(1, 31):
        try:
            result = call(f"{base_url}/bot{token}/getMe")
            print(f"Local API is ready for @{result.get('username', 'unknown')}.")
            break
        except Exception as exc:
            last_error = exc
            time.sleep(2)
    else:
        raise SystemExit(f"Local API did not become ready: {type(last_error).__name__}: {last_error}")
else:
    raise SystemExit("Unknown Telegram API operation.")
PY
}

start_local_api_container() {
  install -d -m 750 "$INSTALL_DIR/data/telegram-bot-api"
  chown 101:101 "$INSTALL_DIR/data/telegram-bot-api"
  docker rm -f "$LOCAL_API_CONTAINER" >/dev/null 2>&1 || true
  docker run -d \
    --name "$LOCAL_API_CONTAINER" \
    --restart unless-stopped \
    --publish 127.0.0.1:8081:8081 \
    --env-file "$LOCAL_API_ENV_FILE" \
    --env TELEGRAM_LOCAL=1 \
    --volume "$INSTALL_DIR/data/telegram-bot-api:/var/lib/telegram-bot-api" \
    "$LOCAL_API_IMAGE"
}

local_api_setup() {
  local api_id api_hash mode max_mb
  need_root || return 1
  safe_install_path || return 1
  service_installed || {
    die "Install the bot before configuring the local Telegram API."
    return 1
  }
  [[ -f "$INSTALL_DIR/.env" ]] || {
    die "The bot .env file was not found. Install and configure the bot first."
    return 1
  }
  read_bot_token >/dev/null || {
    die "BOT_TOKEN is missing. Configure the bot before enabling the local API."
    return 1
  }

  printf '\n%sLocal Telegram Bot API setup%s\n' "$C_BOLD" "$C_RESET"
  info "Create or view your Telegram API credentials at https://my.telegram.org/apps"
  info "The API ID and API Hash are different from your bot token."
  read -r -p "Telegram API ID: " api_id
  [[ "$api_id" =~ ^[0-9]+$ ]] || {
    die "The API ID must contain digits only."
    return 1
  }
  read -r -s -p "Telegram API Hash: " api_hash
  printf '\n'
  [[ "$api_hash" =~ ^[A-Fa-f0-9]{32}$ ]] || {
    die "The API Hash must be exactly 32 hexadecimal characters."
    return 1
  }
  info "The bot checks free disk space before each download; 2000 MB requires more than 2 GB free."
  read -r -p "Maximum GitHub file size in MB [2000] (1-2000): " max_mb
  max_mb="${max_mb:-2000}"
  [[ "$max_mb" =~ ^[0-9]+$ ]] && (( max_mb >= 1 && max_mb <= 2000 )) || {
    die "The maximum file size must be between 1 and 2000 MB."
    return 1
  }

  install_docker_engine || return 1
  log "Downloading the Telegram Bot API server image..."
  docker pull "$LOCAL_API_IMAGE" || {
    die "Could not download the Telegram Bot API image."
    return 1
  }

  install -d -o root -g root -m 700 "$LOCAL_API_ENV_DIR"
  umask 077
  cat >"$LOCAL_API_ENV_FILE" <<ENV
TELEGRAM_API_ID=$api_id
TELEGRAM_API_HASH=$api_hash
ENV
  chmod 600 "$LOCAL_API_ENV_FILE"
  chown root:root "$LOCAL_API_ENV_FILE"
  unset api_hash

  mode="cloud"
  if local_api_enabled; then
    mode="local"
  fi

  log "Stopping the bot before changing its Telegram API endpoint..."
  systemctl stop "$SERVICE_NAME"

  if ! start_local_api_container; then
    die "Could not start the local Telegram API container."
    if [[ "$mode" == "cloud" ]]; then systemctl start "$SERVICE_NAME" || true; fi
    return 1
  fi

  if [[ "$mode" == "cloud" ]]; then
    warn "Telegram requires a successful logOut call before switching from the official API to a local server."
    if ! telegram_api_request "cloud-logout"; then
      die "Cloud API logout failed. The bot remains stopped and its .env configuration is unchanged."
      return 1
    fi
  fi

  write_local_api_settings "$max_mb"

  if ! telegram_api_request "local-check"; then
    warn "Local API configuration was saved, but its connection test failed. The bot remains stopped; inspect Local API logs and retry setup."
    return 1
  fi

  log "Starting the bot with the local Telegram API..."
  systemctl restart "$SERVICE_NAME"
  sleep 3
  if systemctl is-active --quiet "$SERVICE_NAME"; then
    log "Local Telegram Bot API is connected and the bot service is running."
    info "Endpoint: $LOCAL_API_URL (bound to localhost only)"
  else
    warn "The local API is ready, but the bot service did not become active."
    systemctl --no-pager --full status "$SERVICE_NAME" || true
    return 1
  fi
}

local_api_status() {
  if ! command -v docker >/dev/null 2>&1; then
    warn "Docker is not installed; the local Telegram API has not been set up."
    return 0
  fi
  if docker container inspect "$LOCAL_API_CONTAINER" >/dev/null 2>&1; then
    docker ps -a --filter "name=^/$LOCAL_API_CONTAINER$" --format "table {{.Names}}\t{{.Status}}\t{{.Ports}}"
  else
    warn "The local Telegram API container was not found."
  fi
  if local_api_enabled; then
    info "Bot configuration: local Telegram API enabled."
  else
    info "Bot configuration: official Telegram cloud API."
  fi
}

local_api_logs() {
  command -v docker >/dev/null 2>&1 || { die "Docker is not installed."; return 1; }
  docker logs --tail 100 "$LOCAL_API_CONTAINER" 2>&1 || true
}

local_api_menu() {
  local choice
  while true; do
    clear 2>/dev/null || true
    printf '\n%s  LOCAL TELEGRAM BOT API%s\n' "$C_BOLD" "$C_RESET"
    printf '%s\n' \
      "  1) Install and connect local API (automatic setup)" \
      "  2) Local API status" \
      "  3) View local API logs" \
      "  0) Back"
    printf '\n'
    read -r -p "Select an option: " choice || return
    case "$choice" in
      1) local_api_setup; pause ;;
      2) local_api_status; pause ;;
      3) local_api_logs; pause ;;
      0) return ;;
      *) warn "Invalid option."; pause ;;
    esac
  done
}

show_status() {
  if service_installed; then
    systemctl --no-pager --full status "$SERVICE_NAME" || true
  else
    warn "The service has not been installed yet."
  fi
}

start_service() {
  need_root || return 1
  service_installed || { die "Install the bot first."; return 1; }
  systemctl start "$SERVICE_NAME" && log "Start request sent."
}

stop_service() {
  need_root || return 1
  service_installed || { die "The service is not installed."; return 1; }
  systemctl stop "$SERVICE_NAME" && log "Service stopped."
}

restart_service() {
  need_root || return 1
  service_installed || { die "The service is not installed."; return 1; }
  systemctl restart "$SERVICE_NAME" && log "Service restart requested."
}

logs_menu() {
  local choice lines
  while true; do
    clear 2>/dev/null || true
    printf '\n%s  SERVICE LOGS%s\n' "$C_BOLD" "$C_RESET"
    printf '%s\n' "  1) Show the last 100 lines" "  2) Show a custom number of lines" "  3) Follow live logs" "  0) Back"
    printf '\n'
    read -r -p "Select an option: " choice || return
    case "$choice" in
      1) journalctl -u "$SERVICE_NAME" -n 100 --no-pager || true; pause ;;
      2)
        read -r -p "Number of lines: " lines
        if [[ "$lines" =~ ^[1-9][0-9]*$ ]]; then
          journalctl -u "$SERVICE_NAME" -n "$lines" --no-pager || true
        else
          warn "Please enter a valid positive number."
        fi
        pause
        ;;
      3)
        printf 'Press Ctrl+C to stop following the logs.\n'
        journalctl -u "$SERVICE_NAME" -f || true
        ;;
      0) return ;;
      *) warn "Invalid option."; pause ;;
    esac
  done
}

uninstall_app() {
  local mode="$1" phrase
  need_root || return 1
  safe_install_path || return 1

  if [[ "$mode" == "full" ]]; then
    warn "This permanently deletes the source code, service, virtual environment, .env, database, downloads and the entire installation directory."
    confirm "Are you sure you want to permanently remove everything?" || return 0
    read -r -p "Type DELETE to confirm: " phrase
    [[ "$phrase" == "DELETE" ]] || { die "Confirmation did not match. Nothing was deleted."; return 1; }
  else
    warn "The service and application code will be removed. The data, downloads and .env files will be kept."
    confirm "Continue with the removal?" || return 0
  fi

  systemctl disable --now "$SERVICE_NAME" 2>/dev/null || true
  rm -f "/etc/systemd/system/${SERVICE_NAME}.service"
  systemctl daemon-reload
  systemctl reset-failed "$SERVICE_NAME" 2>/dev/null || true
  rm -rf -- "${INSTALL_DIR}/.venv"

  if [[ "$mode" == "full" ]]; then
    if command -v docker >/dev/null 2>&1; then
      docker rm -f "$LOCAL_API_CONTAINER" >/dev/null 2>&1 || true
    fi
    rm -rf -- "$LOCAL_API_ENV_DIR"
    rm -rf -- "$INSTALL_DIR"
  elif [[ -d "$INSTALL_DIR" ]]; then
    find "$INSTALL_DIR" -mindepth 1 -maxdepth 1 \
      ! -name data ! -name downloads ! -name .env -exec rm -rf -- {} +
  fi

  if id "$SERVICE_USER" >/dev/null 2>&1; then
    userdel "$SERVICE_USER" 2>/dev/null || true
  fi
  log "Application removal completed."
  info "Previous journal entries are retained; logs from other services are not affected."
}

uninstall_menu() {
  local choice
  clear 2>/dev/null || true
  printf '\n%s  REMOVE BOT%s\n' "$C_BOLD" "$C_RESET"
  printf '%s\n' "  1) Remove application and keep data, downloads and settings" "  2) Completely remove all project files and data" "  0) Back"
  printf '\n'
  read -r -p "Select an option: " choice || return
  case "$choice" in
    1) uninstall_app safe ;;
    2) uninstall_app full ;;
    0) return ;;
    *) warn "Invalid option."; pause ;;
  esac
}

draw_header() {
  clear 2>/dev/null || true
  local version_line="Not installed"
  local revision="N/A"
  if [[ -d "$INSTALL_DIR/.git" ]]; then
    revision="$(git_cmd rev-parse --short HEAD 2>/dev/null || printf 'unknown')"
  fi
  if [[ -x "$INSTALL_DIR/.venv/bin/python" ]]; then
    version_line="Installed"
  fi
  printf '\n%s' "$C_CYAN"
  cat <<'BANNER'
  ╭────────────────────────────────────────────────────────────────────╮
  │                                                                    │
  │                 GITHUB DOWNLOADER BOT                              │
  │                 CONTROL CENTER                                     │
  │                                                                    │
  ╰────────────────────────────────────────────────────────────────────╯
BANNER
  printf '%s\n' "$C_RESET"
  printf '  %sInstallation%s  %s  │  %sRevision%s  %s\n' "$C_DIM" "$C_RESET" "$version_line" "$C_DIM" "$C_RESET" "$revision"
  printf '  %sLocation%s       %s\n' "$C_DIM" "$C_RESET" "$INSTALL_DIR"
  if service_installed; then
    if systemctl is-active --quiet "$SERVICE_NAME"; then
      printf '  %s●%s Bot service    %sRUNNING%s\n' "$C_GREEN" "$C_RESET" "$C_GREEN" "$C_RESET"
    else
      printf '  %s●%s Bot service    %sSTOPPED%s\n' "$C_RED" "$C_RESET" "$C_RED" "$C_RESET"
    fi
  else
    printf '  %s●%s Bot service    %sNOT INSTALLED%s\n' "$C_YELLOW" "$C_RESET" "$C_YELLOW" "$C_RESET"
  fi
  if local_api_enabled 2>/dev/null; then
    printf '  %s●%s Telegram API   %sLOCAL%s\n' "$C_GREEN" "$C_RESET" "$C_GREEN" "$C_RESET"
  else
    printf '  %s●%s Telegram API   %sCLOUD%s\n' "$C_CYAN" "$C_RESET" "$C_CYAN" "$C_RESET"
  fi
  printf '\n'
}

main_menu() {
  local choice
  while true; do
    draw_header
    printf '  %sAPPLICATION%s\n' "$C_BOLD" "$C_RESET"
    printf '  %s  1  %s Install / Repair Bot\n' "$C_CYAN" "$C_RESET"
    printf '  %s  2  %s Update from GitHub (main)\n' "$C_CYAN" "$C_RESET"
    printf '  %s  3  %s Service Status\n' "$C_CYAN" "$C_RESET"
    printf '  %s  4  %s Start Service\n' "$C_CYAN" "$C_RESET"
    printf '  %s  5  %s Stop Service\n' "$C_CYAN" "$C_RESET"
    printf '  %s  6  %s Restart Service\n' "$C_CYAN" "$C_RESET"
    printf '\n  %sTOOLS & MAINTENANCE%s\n' "$C_BOLD" "$C_RESET"
    printf '  %s  7  %s Logs & Diagnostics\n' "$C_CYAN" "$C_RESET"
    printf '  %s  8  %s Telegram Local Bot API\n' "$C_CYAN" "$C_RESET"
    printf '  %s  9  %s Uninstall / Remove\n' "$C_CYAN" "$C_RESET"
    printf '  %s  0  %s Exit\n' "$C_CYAN" "$C_RESET"
    printf '\n'
    read -r -p "  Choose an option  › " choice || break
    case "$choice" in
      1) install_app; pause ;;
      2) update_app; pause ;;
      3) show_status; pause ;;
      4) start_service; pause ;;
      5) stop_service; pause ;;
      6) restart_service; pause ;;
      7) logs_menu; pause ;;
      8) local_api_menu ;;
      9) uninstall_menu; pause ;;
      0) printf '\n  Goodbye.\n'; break ;;
      *) warn "Invalid selection. Choose one of the displayed options."; pause ;;
    esac
  done
}

if [[ "${1:-}" == "--menu" ]]; then
  main_menu
else
  main "$@"
fi
