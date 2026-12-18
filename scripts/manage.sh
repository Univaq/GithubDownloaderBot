#!/usr/bin/env bash
set -Eeuo pipefail

APP_NAME="github-downloader-bot"
SERVICE_NAME="github-downloader-bot"
SERVICE_USER="githubbot"
SERVICE_GROUP="githubbot"
REPO_URL="https://github.com/Univaq/GithubDownloaderBot.git"
BRANCH="work/production-hardening"
SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"
SOURCE_DIR="$(cd -- "${SCRIPT_DIR}/.." && pwd -P)"
INSTALL_DIR="${INSTALL_DIR:-${SOURCE_DIR}}"
LOG_TAG="[github-bot-installer]"

log() { printf '%s %s\n' "$LOG_TAG" "$*"; }
warn() { printf '%s WARNING: %s\n' "$LOG_TAG" "$*" >&2; }
die() { printf '%s ERROR: %s\n' "$LOG_TAG" "$*" >&2; exit 1; }
need_root() {
  [[ "${EUID}" -eq 0 ]] || die "این دستور باید با sudo اجرا شود؛ مثال: sudo bash scripts/manage.sh install"
}
confirm() {
  local prompt="$1" answer
  read -r -p "$prompt [y/N]: " answer
  [[ "${answer,,}" == "y" || "${answer,,}" == "yes" ]]
}
safe_install_path() {
  local path
  path="$(realpath -m -- "$INSTALL_DIR")"
  [[ "$path" != "/" && "$path" != "/opt" && "$path" != "/var" && "$path" != "/usr" && "$path" != "/home" ]] ||
    die "مسیر نصب برای حذف امن نیست: $path"
  [[ "$path" != "/etc" && "$path" != "/root" && "$path" != "/var/log" ]] ||
    die "مسیر نصب برای حذف امن نیست: $path"
  INSTALL_DIR="$path"
}

install_packages() {
  command -v apt-get >/dev/null 2>&1 || die "این نصب‌کننده فعلاً برای توزیع‌های مبتنی بر Debian/Ubuntu طراحی شده است."
  log "نصب پیش‌نیازهای سیستم..."
  apt-get update
  DEBIAN_FRONTEND=noninteractive apt-get install -y git python3 python3-venv python3-pip
}

select_python() {
  local candidate version
  for candidate in python3.12 python3; do
    if command -v "$candidate" >/dev/null 2>&1; then
      version="$("$candidate" -c 'import sys; print("%d.%d" % sys.version_info[:2])')"
      if "$candidate" -c 'import sys; raise SystemExit(0 if sys.version_info >= (3,12) else 1)'; then
        PYTHON_BIN="$(command -v "$candidate")"
        log "Python مناسب پیدا شد: $version ($PYTHON_BIN)"
        return
      fi
    fi
  done
  die "Python 3.12 یا جدیدتر لازم است. نسخه فعلی سیستم کافی نیست؛ Python 3.12 را نصب و دوباره اجرا کنید."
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
  local token github_token
  if [[ -f "${INSTALL_DIR}/.env" ]]; then
    log "فایل تنظیمات موجود است؛ برای حفظ توکن‌ها بازنویسی نمی‌شود."
    chmod 600 "${INSTALL_DIR}/.env"
    chown "${SERVICE_USER}:${SERVICE_GROUP}" "${INSTALL_DIR}/.env"
    return
  fi
  printf '\nتوکن ربات تلگرام را وارد کنید (ورودی مخفی است).\n'
  read -r -s -p "BOT_TOKEN: " token
  printf '\n'
  [[ -n "$token" ]] || die "BOT_TOKEN نمی‌تواند خالی باشد."
  read -r -s -p "GitHub token (اختیاری؛ برای رد شدن Enter بزنید): " github_token
  printf '\n'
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
  chown "${SERVICE_USER}:${SERVICE_GROUP}" "${INSTALL_DIR}/.env"
  chmod 600 "${INSTALL_DIR}/.env"
  unset token github_token
}

install_app() {
  need_root
  safe_install_path
  install_packages
  select_python

  [[ -f "${SOURCE_DIR}/bot.py" && -f "${SOURCE_DIR}/pyproject.toml" ]] ||
    die "اسکریپت باید از داخل checkout مخزن اجرا شود؛ فایل‌های bot.py و pyproject.toml پیدا نشدند."
  [[ "$INSTALL_DIR" == "$SOURCE_DIR" ]] ||
    die "برای جلوگیری از کپی ناقص، فعلاً INSTALL_DIR باید همان مسیر checkout باشد: $SOURCE_DIR"

  if ! id "$SERVICE_USER" >/dev/null 2>&1; then
    log "ساخت کاربر سیستمی اختصاصی..."
    useradd --system --user-group --home-dir "$INSTALL_DIR" --no-create-home --shell /usr/sbin/nologin "$SERVICE_USER"
  fi
  install -d -o root -g "$SERVICE_GROUP" -m 750 "$INSTALL_DIR"
  install -d -o "$SERVICE_USER" -g "$SERVICE_GROUP" -m 750 "$INSTALL_DIR/data" "$INSTALL_DIR/downloads"
  configure_env

  log "ساخت محیط مجازی Python..."
  if [[ ! -x "${INSTALL_DIR}/.venv/bin/python" ]]; then
    "$PYTHON_BIN" -m venv "${INSTALL_DIR}/.venv"
  fi
  "${INSTALL_DIR}/.venv/bin/python" -m pip install --upgrade pip
  "${INSTALL_DIR}/.venv/bin/python" -m pip install -e "${INSTALL_DIR}"

  chown -R root:"$SERVICE_GROUP" "$INSTALL_DIR"
  chmod 750 "$INSTALL_DIR"
  chown "$SERVICE_USER:$SERVICE_GROUP" "$INSTALL_DIR/.env"
  chown -R "$SERVICE_USER:$SERVICE_GROUP" "$INSTALL_DIR/data" "$INSTALL_DIR/downloads"
  chmod 600 "$INSTALL_DIR/.env"
  chmod 750 "$INSTALL_DIR/data" "$INSTALL_DIR/downloads"

  write_service
  systemctl daemon-reload
  systemctl enable "$SERVICE_NAME"
  if confirm "نصب انجام شد. سرویس همین حالا اجرا شود؟"; then
    systemctl restart "$SERVICE_NAME"
    systemctl --no-pager --full status "$SERVICE_NAME" || true
    log "برای مشاهده لاگ زنده اجرا کنید: sudo bash scripts/manage.sh logs"
  else
    log "سرویس نصب و فعال شد؛ برای اجرا: sudo systemctl start $SERVICE_NAME"
  fi
}

show_status() {
  systemctl --no-pager --full status "$SERVICE_NAME" || true
}
show_logs() {
  local lines="${2:-100}"
  [[ "$lines" =~ ^[0-9]+$ ]] || die "تعداد خطوط باید عدد باشد."
  if [[ "${1:-}" == "--follow" || "${1:-}" == "-f" ]]; then
    journalctl -u "$SERVICE_NAME" -f
  else
    journalctl -u "$SERVICE_NAME" -n "$lines" --no-pager
  fi
}
uninstall_app() {
  need_root
  safe_install_path
  local purge_data="false"
  [[ "${1:-}" == "--purge-data" ]] && purge_data="true"
  log "این عملیات سرویس، محیط مجازی و کد نصب‌شده را حذف می‌کند."
  if [[ "$purge_data" == "true" ]]; then
    warn "حذف دائمی دیتابیس، دانلودها و تنظیمات .env نیز انتخاب شده است."
    confirm "برای ادامه دقیقاً مطمئن هستید؟" || exit 0
    read -r -p "برای تأیید حذف کامل، عبارت DELETE را وارد کنید: " phrase
    [[ "$phrase" == "DELETE" ]] || die "عبارت تأیید درست نبود؛ هیچ فایلی حذف نشد."
  else
    warn "داده‌ها و تنظیمات حفظ می‌شوند و فقط کد/محیط مجازی پاک خواهد شد."
    confirm "حذف سرویس و کد پروژه انجام شود؟" || exit 0
  fi

  systemctl disable --now "$SERVICE_NAME" 2>/dev/null || true
  rm -f "/etc/systemd/system/${SERVICE_NAME}.service"
  systemctl daemon-reload
  systemctl reset-failed "$SERVICE_NAME" 2>/dev/null || true

  rm -rf -- "${INSTALL_DIR}/.venv"
  if [[ "$purge_data" == "true" ]]; then
    rm -rf -- "${INSTALL_DIR}/data" "${INSTALL_DIR}/downloads" "${INSTALL_DIR}/.env"
    if [[ -d "$INSTALL_DIR" ]]; then
      find "$INSTALL_DIR" -mindepth 1 -maxdepth 1 -exec rm -rf -- {} +
    fi
    rmdir -- "$INSTALL_DIR" 2>/dev/null || true
  else
    if [[ -d "$INSTALL_DIR" ]]; then
      find "$INSTALL_DIR" -mindepth 1 -maxdepth 1 \\
        ! -name data ! -name downloads ! -name .env -exec rm -rf -- {} +
    fi
  fi

  if id "$SERVICE_USER" >/dev/null 2>&1; then
    userdel "$SERVICE_USER" 2>/dev/null || true
  fi
  log "حذف انجام شد. لاگ‌های قبلی systemd ممکن است تا زمان پاک‌سازی journal باقی بمانند."
  log "برای پاک‌سازی journal سراسری اقدام خودکار انجام نشد، چون روی سرویس‌های دیگر هم اثر می‌گذارد."
}

usage() {
  cat <<HELP
مدیریت GitHub Downloader Bot

استفاده:
  sudo bash scripts/manage.sh install
  sudo bash scripts/manage.sh status
  sudo bash scripts/manage.sh start|stop|restart
  sudo bash scripts/manage.sh logs [تعداد]
  sudo bash scripts/manage.sh logs --follow
  sudo bash scripts/manage.sh uninstall
  sudo bash scripts/manage.sh uninstall --purge-data

uninstall:
  فایل‌های دیتابیس، دانلودها و .env را حفظ می‌کند.
uninstall --purge-data:
  پس از دو مرحله تأیید، داده‌ها و تنظیمات را نیز برای همیشه حذف می‌کند.

مسیر نصب پیش‌فرض: ${SOURCE_DIR}
برای تعیین مسیر متفاوت، متغیر INSTALL_DIR را تنظیم کنید؛
در حال حاضر نصب باید از داخل همان مسیر checkout انجام شود.
HELP
}
command="${1:-help}"
case "$command" in
  install) install_app ;;
  status) show_status ;;
  start|stop|restart)
    need_root
    systemctl "$command" "$SERVICE_NAME"
    ;;
  logs)
    if [[ "${2:-}" == "--follow" || "${2:-}" == "-f" ]]; then
      show_logs --follow
    else
      show_logs "" "${2:-100}"
    fi
    ;;
  uninstall) shift; uninstall_app "${1:-}" ;;
  help|-h|--help) usage ;;
  *) usage; die "دستور ناشناخته: $command" ;;
esac
