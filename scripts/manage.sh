#!/usr/bin/env bash
set -Eeuo pipefail

SERVICE_NAME="github-downloader-bot"
SERVICE_USER="githubbot"
SERVICE_GROUP="githubbot"
SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"
SOURCE_DIR="$(cd -- "${SCRIPT_DIR}/.." && pwd -P)"
INSTALL_DIR="$SOURCE_DIR"
LOG_TAG="[github-bot]"

log()  { printf '\n%s %s\n' "$LOG_TAG" "$*"; }
warn() { printf '\n%s هشدار: %s\n' "$LOG_TAG" "$*" >&2; }
die()  { printf '\n%s خطا: %s\n' "$LOG_TAG" "$*" >&2; }
pause() { printf '\nبرای بازگشت Enter بزنید...'; read -r _ || true; }
need_root() {
  if [[ "$EUID" -ne 0 ]]; then
    die "برای این عملیات اسکریپت را با sudo اجرا کنید: sudo bash scripts/manage.sh"
    return 1
  fi
}
confirm() {
  local answer
  read -r -p "$1 [y/N]: " answer
  [[ "${answer,,}" == "y" || "${answer,,}" == "yes" ]]
}
safe_install_path() {
  # systemd uses ProtectHome=true; installation must stay outside /home.
  # INSTALL_DIR is derived only from this script, never from the environment.
  if [[ "$INSTALL_DIR" != /opt/* || "$INSTALL_DIR" == /opt ]]; then
    die "مسیر نصب باید داخل /opt باشد؛ مسیر فعلی: $INSTALL_DIR"
    return 1
  fi
  if [[ "$INSTALL_DIR" != "$SOURCE_DIR" || "$INSTALL_DIR" == / ]]; then
    die "مسیر نصب باید دقیقاً پوشه checkout همین اسکریپت باشد."
    return 1
  fi
  if [[ -L "$INSTALL_DIR" ]]; then
    die "پوشه نصب نباید symlink باشد."
    return 1
  fi
}
service_installed() {
  [[ -f "/etc/systemd/system/${SERVICE_NAME}.service" ]] || systemctl list-unit-files "${SERVICE_NAME}.service" --no-legend 2>/dev/null | grep -q "${SERVICE_NAME}.service"
}

install_packages() {
  command -v apt-get >/dev/null 2>&1 || { die "این نسخه فعلاً برای Debian و Ubuntu است."; return 1; }
  log "نصب پیش‌نیازهای سیستم..."
  apt-get update
  DEBIAN_FRONTEND=noninteractive apt-get install -y git python3 python3-venv python3-pip
}
select_python() {
  local candidate version
  for candidate in python3.12 python3; do
    if command -v "$candidate" >/dev/null 2>&1 && "$candidate" -c 'import sys; raise SystemExit(0 if sys.version_info >= (3,12) else 1)'; then
      version="$("$candidate" -c 'import sys; print("%d.%d" % sys.version_info[:2])')"
      PYTHON_BIN="$(command -v "$candidate")"
      log "Python $version انتخاب شد."
      return 0
    fi
  done
  die "Python 3.12 یا جدیدتر نصب نیست. ابتدا آن را نصب کنید."
  return 1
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
    log "فایل .env موجود است؛ تنظیمات قبلی حفظ می‌شود."
    chmod 600 "${INSTALL_DIR}/.env"
    chown "${SERVICE_USER}:${SERVICE_GROUP}" "${INSTALL_DIR}/.env"
    return 0
  fi
  printf '\nتوکن ربات تلگرام را وارد کنید (ورودی مخفی است).\n'
  read -r -s -p "BOT_TOKEN: " token; printf '\n'
  [[ -n "$token" ]] || { die "توکن تلگرام نمی‌تواند خالی باشد."; return 1; }
  read -r -s -p "GitHub token (اختیاری؛ برای رد شدن Enter): " github_token; printf '\n'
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
install_app() {
  need_root || return 1
  safe_install_path || return 1
  [[ "$INSTALL_DIR" == "$SOURCE_DIR" ]] || { die "اسکریپت باید از داخل پوشه checkout اجرا شود."; return 1; }
  [[ -f "${SOURCE_DIR}/bot.py" && -f "${SOURCE_DIR}/pyproject.toml" ]] || { die "فایل‌های پروژه پیدا نشدند."; return 1; }
  install_packages || return 1
  select_python || return 1

  if ! id "$SERVICE_USER" >/dev/null 2>&1; then
    log "ساخت کاربر سیستمی اختصاصی..."
    useradd --system --user-group --home-dir "$INSTALL_DIR" --no-create-home --shell /usr/sbin/nologin "$SERVICE_USER"
  fi
  install -d -o root -g "$SERVICE_GROUP" -m 750 "$INSTALL_DIR"
  install -d -o "$SERVICE_USER" -g "$SERVICE_GROUP" -m 750 "$INSTALL_DIR/data" "$INSTALL_DIR/downloads"
  configure_env || return 1

  log "آماده‌سازی محیط Python و نصب برنامه..."
  [[ -x "${INSTALL_DIR}/.venv/bin/python" ]] || "$PYTHON_BIN" -m venv "${INSTALL_DIR}/.venv"
  "${INSTALL_DIR}/.venv/bin/python" -m pip install --upgrade pip
  "${INSTALL_DIR}/.venv/bin/python" -m pip install -e "$INSTALL_DIR"

  # The service user must be able to traverse and read the root-owned venv.
  # Repair existing environments too, not only newly-created ones.
  chmod -R a+rX,u+w,go-w "${INSTALL_DIR}/.venv"

  chown -R root:"$SERVICE_GROUP" "$INSTALL_DIR"
  chown "${SERVICE_USER}:${SERVICE_GROUP}" "${INSTALL_DIR}/.env"
  chown -R "${SERVICE_USER}:${SERVICE_GROUP}" "${INSTALL_DIR}/data" "${INSTALL_DIR}/downloads"
  chmod 750 "$INSTALL_DIR" "${INSTALL_DIR}/data" "${INSTALL_DIR}/downloads"
  chmod 600 "${INSTALL_DIR}/.env"

  write_service
  systemctl daemon-reload
  systemctl enable "$SERVICE_NAME"
  if confirm "نصب تمام شد. ربات را همین حالا اجرا کنم؟"; then
    systemctl restart "$SERVICE_NAME"
    systemctl --no-pager --full status "$SERVICE_NAME" || true
  else
    log "نصب انجام شد. هر زمان خواستید از منو گزینه شروع سرویس را انتخاب کنید."
  fi
}
show_status() {
  if service_installed; then systemctl --no-pager --full status "$SERVICE_NAME" || true
  else warn "سرویس هنوز نصب نشده است."; fi
}
start_service() {
  need_root || return 1
  service_installed || { die "ابتدا ربات را نصب کنید."; return 1; }
  systemctl start "$SERVICE_NAME" && log "درخواست شروع سرویس ارسال شد."
}
stop_service() {
  need_root || return 1
  service_installed || { die "سرویس نصب نشده است."; return 1; }
  systemctl stop "$SERVICE_NAME" && log "سرویس متوقف شد."
}
restart_service() {
  need_root || return 1
  service_installed || { die "سرویس نصب نشده است."; return 1; }
  systemctl restart "$SERVICE_NAME" && log "سرویس راه‌اندازی مجدد شد."
}
logs_menu() {
  local choice lines
  while true; do
    clear 2>/dev/null || true
    printf '%s\n' "========== مدیریت لاگ =========="
    printf '%s\n' "1) نمایش 100 خط آخر" "2) نمایش تعداد دلخواه" "3) نمایش زنده لاگ‌ها" "0) بازگشت"
    read -r -p "انتخاب شما: " choice || return
    case "$choice" in
      1) journalctl -u "$SERVICE_NAME" -n 100 --no-pager || true; pause ;;
      2)
        read -r -p "چند خط نمایش داده شود؟ " lines
        if [[ "$lines" =~ ^[1-9][0-9]*$ ]]; then journalctl -u "$SERVICE_NAME" -n "$lines" --no-pager || true
        else warn "عدد واردشده معتبر نیست."; fi
        pause ;;
      3) printf 'برای خروج از نمایش زنده Ctrl+C بزنید.\n'; journalctl -u "$SERVICE_NAME" -f || true ;;
      0) return ;;
      *) warn "گزینه نامعتبر است."; pause ;;
    esac
  done
}
uninstall_app() {
  local mode="$1" phrase
  need_root || return 1
  safe_install_path || return 1
  if [[ "$mode" == "full" ]]; then
    warn "این گزینه کد، سرویس، محیط مجازی، فایل .env، دیتابیس، دانلودها و کل پوشه نصب را برای همیشه حذف می‌کند."
    confirm "آیا از حذف کامل مطمئن هستید؟" || return 0
    read -r -p "برای تأیید نهایی عبارت DELETE را وارد کنید: " phrase
    [[ "$phrase" == "DELETE" ]] || { die "تأیید نادرست بود؛ حذف انجام نشد."; return 1; }
  else
    warn "سرویس و کد حذف می‌شوند؛ پوشه data، downloads و فایل .env باقی می‌مانند."
    confirm "ادامه می‌دهید؟" || return 0
  fi

  systemctl disable --now "$SERVICE_NAME" 2>/dev/null || true
  rm -f "/etc/systemd/system/${SERVICE_NAME}.service"
  systemctl daemon-reload
  systemctl reset-failed "$SERVICE_NAME" 2>/dev/null || true
  rm -rf -- "${INSTALL_DIR}/.venv"

  if [[ "$mode" == "full" ]]; then
    rm -rf -- "${INSTALL_DIR}"
  else
    if [[ -d "$INSTALL_DIR" ]]; then
      find "$INSTALL_DIR" -mindepth 1 -maxdepth 1 ! -name data ! -name downloads ! -name .env -exec rm -rf -- {} +
    fi
  fi
  if id "$SERVICE_USER" >/dev/null 2>&1; then userdel "$SERVICE_USER" 2>/dev/null || true; fi
  log "حذف برنامه انجام شد."
  log "لاگ‌های قبلی در journal سراسری باقی می‌مانند و برای جلوگیری از حذف لاگ سرویس‌های دیگر پاک نمی‌شوند."
}
uninstall_menu() {
  local choice
  clear 2>/dev/null || true
  printf '%s\n' "========== حذف ربات =========="
  printf '%s\n' "1) حذف برنامه با حفظ دیتابیس، دانلودها و تنظیمات" "2) حذف کامل همه فایل‌ها و اطلاعات" "0) بازگشت"
  read -r -p "انتخاب شما: " choice || return
  case "$choice" in
    1) uninstall_app safe ;;
    2) uninstall_app full ;;
    0) return ;;
    *) warn "گزینه نامعتبر است."; pause ;;
  esac
}
main_menu() {
  local choice
  while true; do
    clear 2>/dev/null || true
    printf '%s\n' "============================================"
    printf '%s\n' "       مدیریت GitHub Downloader Bot"
    printf '%s\n' "============================================"
    printf 'مسیر پروژه: %s\n\n' "$INSTALL_DIR"
    printf '%s\n' \
      "1) نصب آسان ربات" \
      "2) وضعیت سرویس" \
      "3) اجرای ربات" \
      "4) توقف ربات" \
      "5) راه‌اندازی مجدد ربات" \
      "6) مدیریت و مشاهده لاگ‌ها" \
      "7) حذف ربات" \
      "0) خروج"
    printf '\n'
    read -r -p "شماره گزینه را وارد کنید: " choice || break
    case "$choice" in
      1) install_app; pause ;;
      2) show_status; pause ;;
      3) start_service; pause ;;
      4) stop_service; pause ;;
      5) restart_service; pause ;;
      6) logs_menu ;;
      7) uninstall_menu; pause ;;
      0) printf 'خروج از برنامه.\n'; break ;;
      *) warn "گزینه نامعتبر است."; pause ;;
    esac
  done
}

main_menu
