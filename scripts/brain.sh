#!/usr/bin/env bash
# Run and maintain a local test copy (Ubuntu / WSL). Installed as `brain`.
#
#   brain            start the app and open it in the browser
#   brain update     get the latest code and rebuild
#   brain user       add an admin user
#   brain reset      delete all data and load the synthetic demo again
#   brain empty      delete all data and start empty (for testing with your own Excel file)
#
# This is a test copy: it runs in debug mode on SQLite and listens on this
# computer only. The company server uses docker-compose.yml instead.
set -euo pipefail

SCRIPT="$(readlink -f "${BASH_SOURCE[0]}")"
ROOT="$(cd "$(dirname "$SCRIPT")/.." && pwd)"
BACK="$ROOT/backend"
FRONT="$ROOT/frontend"
VENV="$BACK/.venv"
PORT="${BRAIN_PORT:-8000}"
URL="http://localhost:$PORT/"
export BRAIN_DEBUG=1

say() { printf '\n\033[1;34m==> %s\033[0m\n' "$*"; }
ok() { printf '\033[1;32m%s\033[0m\n' "$*"; }
die() { printf '\n\033[1;31mخطا: %s\033[0m\n' "$*" >&2; exit 1; }

has_tty() { [ -t 0 ] || { [ -r /dev/tty ] && (: </dev/tty) 2>/dev/null; }; }

# ask "question" default → answer (reads from the terminal even when piped from curl)
ask() {
  local answer=""
  if has_tty; then read -r -p "$1 " answer </dev/tty || true; fi
  printf '%s' "${answer:-$2}"
}

is_wsl() { grep -qi microsoft /proc/version 2>/dev/null; }

load_node() {
  export NVM_DIR="${NVM_DIR:-$HOME/.nvm}"
  # shellcheck disable=SC1091
  if ! command -v node >/dev/null && [ -s "$NVM_DIR/nvm.sh" ]; then . "$NVM_DIR/nvm.sh"; fi
  command -v node >/dev/null || die "Node.js پیدا نشد. نصب‌کننده (install.sh) را دوباره اجرا کنید."
}

manage() { (cd "$BACK" && "$VENV/bin/python" manage.py "$@"); }

build() {
  load_node
  say "ساخت رابط کاربری"
  (cd "$FRONT" && npm ci --no-audit --no-fund --loglevel=error && npm run build --silent >/dev/null)
  say "نصب کتابخانه‌های Python"
  [ -x "$VENV/bin/python" ] || python3 -m venv "$VENV"
  "$VENV/bin/pip" install -q --disable-pip-version-check -r "$BACK/requirements.txt"
  say "آماده‌سازی پایگاه داده"
  manage migrate -v0
}

has_admin() {
  manage shell -v0 -c "import sys; from django.contrib.auth.models import User; sys.exit(0 if User.objects.filter(is_superuser=True).exists() else 1)"
}

has_sales() {
  manage shell -v0 -c "import sys; from warehouse.models import SalesLine; sys.exit(0 if SalesLine.objects.exists() else 1)"
}

create_admin() {
  local user="${BRAIN_ADMIN_USER:-}" pass="${BRAIN_ADMIN_PASSWORD:-}" again=""
  if [ -z "$user" ]; then user="$(ask "نام کاربری مدیر [admin]:" admin)"; fi
  if [ -z "$pass" ]; then
    has_tty || die "برای ساخت کاربر، دستور «brain user» را در ترمینال اجرا کنید."
    while true; do
      read -r -s -p "گذرواژه (دست‌کم ۸ نویسه): " pass </dev/tty; echo
      read -r -s -p "تکرار گذرواژه: " again </dev/tty; echo
      if [ "${#pass}" -lt 8 ]; then echo "گذرواژه کوتاه است."; elif [ "$pass" != "$again" ]; then echo "دو گذرواژه یکی نیستند."; else break; fi
    done
  fi
  DJANGO_SUPERUSER_PASSWORD="$pass" manage createsuperuser --noinput --username "$user" --email "$user@localhost" >/dev/null
  ok "کاربر «$user» ساخته شد."
}

windows_shortcut() {
  is_wsl || return 0
  local desktop target
  desktop="$(cd /mnt/c 2>/dev/null && powershell.exe -NoProfile -Command "[Environment]::GetFolderPath('Desktop')" 2>/dev/null | tr -d '\r')" || return 0
  [ -n "$desktop" ] || return 0
  target="$(wslpath "$desktop")/Brain.bat" || return 0
  printf '@echo off\r\ntitle Brain - sales analytics (test)\r\necho Starting Brain... keep this window open while you use it.\r\nwsl.exe -d %s -- bash -lc "%s start"\r\n' \
    "${WSL_DISTRO_NAME:-Ubuntu}" "$ROOT/scripts/brain.sh" >"$target" 2>/dev/null || return 0
  ok "میانبر «Brain» روی دسکتاپ ویندوز ساخته شد."
}

open_browser() {
  if is_wsl; then
    (cd /mnt/c 2>/dev/null && cmd.exe /c start "" "$URL" >/dev/null 2>&1) || true
  elif command -v xdg-open >/dev/null; then
    xdg-open "$URL" >/dev/null 2>&1 || true
  fi
}

start() {
  [ -f "$ROOT/backend/web/static/web/index.html" ] || build
  if (echo >"/dev/tcp/127.0.0.1/$PORT") 2>/dev/null; then
    ok "برنامه از قبل در حال اجراست: $URL"
    open_browser
    return 0
  fi
  say "اجرای برنامه در $URL — برای توقف Ctrl+C را بزنید"
  ( for _ in $(seq 1 60); do
      if (echo >"/dev/tcp/127.0.0.1/$PORT") 2>/dev/null; then open_browser; exit 0; fi
      sleep 0.5
    done ) &
  cd "$BACK"
  exec "$VENV/bin/python" manage.py runserver "127.0.0.1:$PORT"
}

reset_data() {
  local demo="$1" answer
  answer="$(ask "همه داده‌های این نسخه آزمایشی پاک می‌شود. ادامه می‌دهید؟ [y/N]" n)"
  [[ "$answer" =~ ^[YyبB] ]] || { echo "لغو شد."; return 0; }
  rm -f "$BACK/db.sqlite3"
  manage migrate -v0
  if [ "$demo" = 1 ]; then say "بارگذاری داده ساختگی (حدود ۱۵ ثانیه)"; manage seed_demo; fi
  create_admin
}

setup() {
  build
  if ! has_sales; then
    local demo="${BRAIN_DEMO:-}"
    [ -n "$demo" ] || demo="$(ask "داده ساختگی نمونه برای دیدن برنامه بارگذاری شود؟ [Y/n]" y)"
    if [[ "$demo" =~ ^[Yy1بB] ]]; then say "بارگذاری داده ساختگی (حدود ۱۵ ثانیه)"; manage seed_demo; fi
  fi
  has_admin || create_admin
  windows_shortcut
  ok "
نصب تمام شد.
  اجرا:              brain          (یا دوبار کلیک روی «Brain» در دسکتاپ ویندوز)
  به‌روزرسانی:       brain update
  کاربر تازه:        brain user
  شروع دوباره:       brain reset   /   brain empty
آدرس: $URL"
  case ":$PATH:" in *":$HOME/.local/bin:"*) ;; *) echo "(اگر دستور brain شناخته نشد، یک بار ترمینال را ببندید و باز کنید.)";; esac
  if [ -z "${BRAIN_NO_START:-}" ] && [[ "$(ask "برنامه همین حالا اجرا شود؟ [Y/n]" y)" =~ ^[Yy1بB] ]]; then start; fi
}

case "${1:-start}" in
  start) start ;;
  setup) setup ;;
  update) git -C "$ROOT" pull --ff-only; build; ok "به‌روز شد. اجرا: brain" ;;
  user) create_admin ;;
  reset) reset_data 1 ;;
  empty) reset_data 0 ;;
  help | -h | --help) sed -n '2,12p' "$SCRIPT" | sed 's/^# \{0,1\}//' ;;
  *) die "دستور ناشناخته: $1 (راهنما: brain help)" ;;
esac
