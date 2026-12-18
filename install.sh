#!/usr/bin/env bash
# GitHub Downloader Bot — one-command installer and manager bootstrap.
# Supported platforms: Debian/Ubuntu with systemd.
set -Eeuo pipefail

readonly REPO_URL="https://github.com/Univaq/GithubDownloaderBot.git"
readonly REPO_BRANCH="main"
readonly INSTALL_DIR="/opt/github-downloader-bot"
readonly MANAGER_RELATIVE_PATH="scripts/manage.sh"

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
    if command -v sudo >/dev/null 2>&1; then
      say "Administrator permission is required. Re-launching with sudo..."
      exec sudo -E bash "$0" "$@"
    fi
    fail "Please run this installer as root."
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
  [[ -f "$INSTALL_DIR/$MANAGER_RELATIVE_PATH" ]] ||
    fail "The management menu was not found in the downloaded project."
  chmod 750 "$INSTALL_DIR/$MANAGER_RELATIVE_PATH"
  say "Opening the interactive management menu..."
  cd "$INSTALL_DIR"
  exec bash "$INSTALL_DIR/$MANAGER_RELATIVE_PATH"
}

main() {
  show_banner
  require_root "$@"
  check_platform
  install_bootstrap_dependencies
  prepare_project
  launch_manager
}

main "$@"
