#!/usr/bin/env bash
# One-command install of a local test copy on Ubuntu or WSL (Windows).
#
#   curl -fsSL https://raw.githubusercontent.com/jafarmrt/brain/claude/brain-foundation/scripts/install.sh | bash
#
# Installs what is missing (git, Python, Node 22), downloads the code to ~/brain,
# builds it, creates the `brain` command and, on WSL, a desktop shortcut.
# Running it again updates an existing install.
set -euo pipefail

REPO_URL="${BRAIN_REPO:-https://github.com/jafarmrt/brain.git}"
BRANCH="${BRAIN_BRANCH:-claude/brain-foundation}"
DIR="${BRAIN_HOME:-$HOME/brain}"

say() { printf '\n\033[1;34m==> %s\033[0m\n' "$*"; }
die() { printf '\n\033[1;31mخطا: %s\033[0m\n' "$*" >&2; exit 1; }

command -v dpkg >/dev/null || die "این نصب‌کننده فقط برای Ubuntu یا WSL است."

# 1. System packages
# Check what actually works rather than package names.
missing=()
command -v git >/dev/null || missing+=(git)
command -v curl >/dev/null || missing+=(curl ca-certificates)
command -v python3 >/dev/null || missing+=(python3)
python3 -c 'import venv, ensurepip' 2>/dev/null || missing+=(python3-venv)
if ((${#missing[@]})); then
  say "نصب بسته‌های لازم: ${missing[*]} (ممکن است گذرواژه Ubuntu را بپرسد)"
  SUDO=""
  [ "$(id -u)" -ne 0 ] && SUDO="sudo"
  $SUDO apt-get update -qq
  $SUDO apt-get install -y -qq "${missing[@]}"
fi
python3 -c 'import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)' \
  || die "Python 3.10 یا جدیدتر لازم است (Ubuntu 22.04 یا جدیدتر)."

# 2. Node 22 (through nvm, in the user's home; no system change)
export NVM_DIR="${NVM_DIR:-$HOME/.nvm}"
node_ok() { command -v node >/dev/null && [ "$(node -p 'process.versions.node.split(".")[0]')" -ge 18 ]; }
if ! node_ok && [ -s "$NVM_DIR/nvm.sh" ]; then
  # shellcheck disable=SC1091
  . "$NVM_DIR/nvm.sh"
fi
if ! node_ok; then
  say "نصب Node.js نسخه ۲۲"
  [ -s "$NVM_DIR/nvm.sh" ] || curl -fsSL https://raw.githubusercontent.com/nvm-sh/nvm/v0.40.1/install.sh | bash >/dev/null
  # shellcheck disable=SC1091
  . "$NVM_DIR/nvm.sh"
  nvm install 22 >/dev/null
fi

# 3. Code
if [ -d "$DIR/.git" ]; then
  say "به‌روزرسانی کد در $DIR"
  git -C "$DIR" pull --ff-only
else
  git ls-remote --exit-code --heads "$REPO_URL" "$BRANCH" >/dev/null 2>&1 || BRANCH=main
  say "دریافت کد در $DIR"
  git clone -q -b "$BRANCH" "$REPO_URL" "$DIR"
fi

# 4. The `brain` command, then build and first-time setup
mkdir -p "$HOME/.local/bin"
ln -sf "$DIR/scripts/brain.sh" "$HOME/.local/bin/brain"
exec bash "$DIR/scripts/brain.sh" setup
