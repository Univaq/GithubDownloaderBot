#!/usr/bin/env bash
set -Eeuo pipefail

SERVICE_NAME="github-downloader-bot"
SERVICE_USER="githubbot"
SERVICE_GROUP="githubbot"
SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"
SOURCE_DIR="$(cd -- "${SCRIPT_DIR}/.." && pwd -P)"
INSTALL_DIR="$SOURCE_DIR"
PYTHON_BIN=""
VERSION="2.0.0"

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
  [[ -n "$current_branch" ]] || { die "Could not detect the current Git branch."; return 1; }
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
      7) logs_menu ;;
      8) uninstall_menu; pause ;;
      0) printf '\nGoodbye.\n'; break ;;
      *) warn "Invalid option. Please choose a number from the menu."; pause ;;
    esac
  done
}

main_menu
