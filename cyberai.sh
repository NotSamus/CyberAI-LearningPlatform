#!/usr/bin/env bash
# CyberAI server console: a menu for the jobs done on the class server, run from your own computer.
#   ./cyberai.sh
# It asks once for the server (user@host as you would type it after `ssh`, or "local" for this
# computer) and for the project's folder there, and keeps them in ~/.config/cyberai/server.
# Each item runs the project's own script on the server over SSH:
#   install -> deploy/scripts/host-setup.sh      backup, restore -> backup.sh
set -uo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
CONFIG="${CYBERAI_CONFIG:-$HOME/.config/cyberai/server}"

if [ -t 1 ] && [ -z "${NO_COLOR:-}" ]; then
  CYAN=$'\033[36m' GREEN=$'\033[32m' YELLOW=$'\033[33m' RED=$'\033[31m' BOLD=$'\033[1m' DIM=$'\033[2m' OFF=$'\033[0m'
else
  CYAN="" GREEN="" YELLOW="" RED="" BOLD="" DIM="" OFF=""
fi

SERVER="" REMOTE_DIR="" COMPOSE_FILE=""

# Read as key=value, never sourced: the file only ever holds these three values.
load_config() {
  [ -f "$CONFIG" ] || return 0
  local key value
  while IFS='=' read -r key value; do
    case "$key" in SERVER|REMOTE_DIR|COMPOSE_FILE) printf -v "$key" '%s' "$value" ;; esac
  done < "$CONFIG"
}

# A server name goes on ssh's command line: one starting with "-" would be read as an option there.
valid_server() { [[ "$1" == local || "$1" =~ ^[A-Za-z0-9_.@:][A-Za-z0-9_.@:-]*$ ]]; }

configure() {
  local answer default
  echo
  echo "${BOLD}Server${OFF}: user@host (or a Host from ~/.ssh/config), or \"local\" for this computer."
  read -r -p "Server [${SERVER:-local}]: " answer || return 1
  answer="${answer:-${SERVER:-local}}"
  valid_server "$answer" || { echo "${RED}Not a server name: $answer${OFF}"; return 1; }
  SERVER="$answer"

  if [ "$SERVER" = local ]; then default="$ROOT_DIR"; else default="${REMOTE_DIR:-~/CyberAI-LearningPlatform}"; fi
  read -r -p "Project folder there [$default]: " answer || return 1
  REMOTE_DIR="${answer:-$default}"
  [[ "$REMOTE_DIR" != *$'\n'* && "$REMOTE_DIR" != *=* ]] || { echo "${RED}Not a folder name.${OFF}"; return 1; }

  if [ "$SERVER" = local ]; then default=deploy/docker-compose.dev.yml; else default=deploy/docker-compose.yml; fi
  read -r -p "Compose file, in that folder [${COMPOSE_FILE:-$default}]: " answer || return 1
  COMPOSE_FILE="${answer:-${COMPOSE_FILE:-$default}}"
  [[ "$COMPOSE_FILE" =~ ^[A-Za-z0-9_./-]+$ ]] || { echo "${RED}Not a file name: $COMPOSE_FILE${OFF}"; return 1; }

  mkdir -p "$(dirname "$CONFIG")"
  (umask 077; printf 'SERVER=%s\nREMOTE_DIR=%s\nCOMPOSE_FILE=%s\n' "$SERVER" "$REMOTE_DIR" "$COMPOSE_FILE" > "$CONFIG")
  echo "${GREEN}Saved in $CONFIG${OFF}"
}

# The project folder as the server's shell should see it: a leading ~ stays the server's home.
dir_expr() {
  case "$REMOTE_DIR" in
    "~" | "~/"*) printf '"$HOME"%s' "$(printf '%q' "${REMOTE_DIR#\~}")" ;;
    *) printf '%q' "$REMOTE_DIR" ;;
  esac
}

# $1: a command, run in the project's folder on the server, with this terminal (prompts work).
on_server() {
  local cmd="cd $(dir_expr) && $1"
  if [ "$SERVER" = local ]; then bash -c "$cmd"; else ssh -t -- "$SERVER" "$cmd"; fi
}

ask_yes() {
  local answer=""
  read -r -p "$1 Type yes to go on: " answer || true
  [ "$answer" = yes ]
}

# Sent to the server's bash on its input, so nothing has to be installed there first.
# $1: project folder, $2: compose file in it.
check_script() {
  cat <<'EOF'
dir=$1 compose=$2 problems=0
ok()   { printf '  \033[32m✔\033[0m %-22s %s\n' "$1" "$2"; }
note() { printf '  \033[33m•\033[0m %-22s %s\n' "$1" "$2"; }
bad()  { printf '  \033[31m✘\033[0m %-22s %s\n' "$1" "$2"; problems=$((problems + 1)); }
have() { command -v "$1" >/dev/null 2>&1; }

echo "Tools"
for tool in git curl docker; do
  if have "$tool"; then ok "$tool" "$("$tool" --version 2>&1 | head -n 1)"; else bad "$tool" "not installed"; fi
done
if docker compose version >/dev/null 2>&1; then ok "docker compose" "$(docker compose version --short 2>/dev/null)"; else bad "docker compose" "not installed"; fi
if docker info >/dev/null 2>&1; then ok "docker daemon" "running"
elif have docker; then bad "docker daemon" "not running, or $(id -un) is not in the docker group"; fi

echo "GPU"
if have nvidia-smi; then ok "nvidia driver" "$(nvidia-smi --query-gpu=name,driver_version --format=csv,noheader 2>/dev/null | head -n 1)"
else note "nvidia driver" "none (fine without GPU notebooks)"; fi
if have nvidia-ctk; then ok "container toolkit" "$(nvidia-ctk --version 2>/dev/null | head -n 1)"
else note "container toolkit" "none (fine without GPU notebooks)"; fi

echo "Project"
if [ -d "$dir" ]; then ok "folder" "$dir"; else bad "folder" "$dir is missing (git clone the project there)"; fi
if [ -f "$dir/$compose" ]; then ok "compose file" "$compose"; else bad "compose file" "$compose is missing"; fi
case "$compose" in
  *dev.yml) ;;
  *) if [ -f "$dir/deploy/.env" ]; then ok "secrets" "deploy/.env"
     else bad "secrets" "deploy/.env is missing (deploy/scripts/make-env.sh makes it)"; fi ;;
esac
if docker image inspect cyberai/notebook-cpu >/dev/null 2>&1; then ok "notebook image" "cyberai/notebook-cpu"
else bad "notebook image" "not built (see deploy/images/cpu/Dockerfile)"; fi
[ -d "$dir" ] && ok "free disk" "$(df -h "$dir" | awk 'NR == 2 { print $4 }') at $dir"
if [ -f "$dir/$compose" ] && docker info >/dev/null 2>&1; then
  running="$(docker compose -f "$dir/$compose" ps --services --status running 2>/dev/null | tr '\n' ' ')"
  if [ -n "${running// /}" ]; then ok "running" "$running"; else note "running" "nothing (the site is stopped)"; fi
fi

echo
if [ "$problems" -eq 0 ]; then printf '\033[32mEverything needed is there.\033[0m\n'
else printf '\033[31m%s problem(s) above.\033[0m Option 1 installs the tools.\n' "$problems"; fi
EOF
}

connect() {
  if [ "$SERVER" = local ]; then echo "The server is this computer: nothing to connect to."; return; fi
  echo "Connecting to $SERVER (exit to come back)…"
  ssh -t -- "$SERVER" "cd $(dir_expr) 2>/dev/null; exec \"\$SHELL\" -l"
}

install_deps() {
  if [ "$SERVER" = local ] && [ "$(uname)" = Darwin ]; then
    echo "This installs a Linux server (Ubuntu). On a Mac: Docker Desktop, and the CyberP conda environment."
    return
  fi
  echo "This runs deploy/scripts/host-setup.sh on $SERVER, with sudo: the NVIDIA driver, Docker,"
  echo "the NVIDIA container toolkit, and a firewall that lets in only SSH and the website."
  echo "After a driver install it asks for a reboot: reboot the server, then run this again."
  ask_yes "Install on $SERVER?" || { echo "Nothing was installed."; return; }
  on_server "bash deploy/scripts/host-setup.sh"
}

check_deps() {
  echo "Checking ${SERVER}…"
  local args
  args="$(dir_expr) $(printf '%q' "$COMPOSE_FILE")"
  if [ "$SERVER" = local ]; then
    eval "bash -s -- $args" < <(check_script)
  else
    ssh -- "$SERVER" "bash -s -- $args" < <(check_script)
  fi
}

backup() {
  on_server "COMPOSE_FILE=$(printf '%q' "$COMPOSE_FILE") ./backup.sh"
}

restore() {
  local choice
  on_server "COMPOSE_FILE=$(printf '%q' "$COMPOSE_FILE") ./backup.sh list" || return
  echo
  read -r -p "Backup to restore: a day (2026-12-18), a full name, or Enter for the newest: " choice || return
  [[ "$choice" =~ ^[A-Za-z0-9_.-]*$ ]] || { echo "${RED}Not a backup name: $choice${OFF}"; return; }
  # backup.sh asks before it changes anything, refuses while the site runs, and saves the current state first.
  on_server "COMPOSE_FILE=$(printf '%q' "$COMPOSE_FILE") ./backup.sh restore $(printf '%q' "$choice")"
}

banner() {
  printf '%s' "$CYAN"
  cat <<'EOF'
     .-----------------------.
     |\_____________________/|
     | |                   | |
EOF
  printf '     | |     %sC Y B E R%s%s     | |\n' "$BOLD$GREEN" "$OFF" "$CYAN"
  printf '     | |        %sA I%s%s        | |\n' "$BOLD$GREEN" "$OFF" "$CYAN"
  cat <<'EOF'
     | |                   | |
      \ \                 / /
       \ \               / /
        \ \             / /
         \ \           / /
          \ \_________/ /
           '._________.'
EOF
  printf '%s\n' "$OFF"
  printf '  %sCyberAI Learning Platform%s · server console\n' "$BOLD" "$OFF"
  printf '  %sServer: %s   Folder: %s%s\n\n' "$DIM" "$SERVER" "$REMOTE_DIR" "$OFF"
}

menu() {
  printf '  %s[0]%s Connect to the server (SSH)\n' "$CYAN" "$OFF"
  printf '  %s[1]%s Install dependencies\n' "$CYAN" "$OFF"
  printf '  %s[2]%s Check dependencies\n' "$CYAN" "$OFF"
  printf '  %s[3]%s Back up the platform\n' "$CYAN" "$OFF"
  printf '  %s[4]%s Restore data from a backup\n' "$CYAN" "$OFF"
  printf '  %s[5]%s Change server\n' "$CYAN" "$OFF"
  printf '  %s[q]%s Quit\n\n' "$CYAN" "$OFF"
}

load_config
if [ -z "$SERVER" ]; then
  echo "${BOLD}First run: which server is the platform on?${OFF}"
  configure || exit 1
fi

while true; do
  [ -t 1 ] && clear
  banner
  menu
  read -r -p "  Choose: " choice || { echo; exit 0; }
  echo
  case "$choice" in
    0) connect ;;
    1) install_deps ;;
    2) check_deps ;;
    3) backup ;;
    4) restore ;;
    5) configure ;;
    q | Q) exit 0 ;;
    *) echo "${YELLOW}Choose 0-5, or q.${OFF}" ;;
  esac
  echo
  read -r -p "  ${DIM}Enter: back to the menu${OFF}" _ || exit 0
done
