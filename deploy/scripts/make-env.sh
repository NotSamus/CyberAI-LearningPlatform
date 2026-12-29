#!/usr/bin/env bash
# Create deploy/.env from .env.example and give every secret that is still unset (empty or
# "change-me") a new value from `openssl rand -hex 32`. Secrets that already have a value are kept:
# a new POSTGRES_PASSWORD or JUPYTERHUB_CRYPT_KEY breaks a server that is already running.
# Usage: bash make-env.sh [--ip | --ip=ADDRESS] [deploy folder]   (default: the current folder; safe to run again)
#   --ip   no domain name: the site on http://<this server's address>, the notebooks on :8081
#          (docker-compose.ip.yml). The address is found as dev.sh --lan finds it; --ip=10.0.0.5 gives it.
set -euo pipefail

IP_MODE="" ADDRESS="" FOLDER="."
for arg in "$@"; do
  case "$arg" in
    --ip) IP_MODE=1 ;;
    --ip=*) IP_MODE=1 ADDRESS="${arg#--ip=}" ;;
    -*) echo "Unknown option: $arg" >&2; exit 1 ;;
    *) FOLDER="$arg" ;;
  esac
done
cd "$FOLDER"
SECRETS="OAUTH_CLIENT_SECRET PLATFORM_HUB_API_TOKEN JUPYTERHUB_CRYPT_KEY POSTGRES_PASSWORD GRADER_TOKEN"

# The same address ./dev.sh --lan uses (and Next.js shows as "Network:").
lan_address() {
  if command -v ipconfig >/dev/null 2>&1; then    # macOS
    for interface in en0 en1 en2 en3 en4 en5; do
      ipconfig getifaddr "$interface" 2>/dev/null && return
    done
  else
    hostname -I 2>/dev/null | awk '{print $1}'
  fi
}

# Replaces the line KEY=... in .env, or adds it when there is none.
set_value() {
  if grep -q "^$1=" .env; then
    awk -v k="$1" -v v="$2" 'index($0, k "=") == 1 { print k "=" v; next } { print }' .env > .env.tmp
    mv .env.tmp .env
  else
    echo "$1=$2" >> .env
  fi
}

if [ -n "$IP_MODE" ]; then
  ADDRESS="${ADDRESS:-$(lan_address)}"
  # shortcut: IPv4 only; an IPv6 address would need [brackets] in every origin.
  [[ "$ADDRESS" =~ ^[0-9]{1,3}(\.[0-9]{1,3}){3}$ ]] \
    || { echo "Could not find this server's address (got \"$ADDRESS\"). Give it: --ip=10.0.0.5" >&2; exit 1; }
fi

command -v openssl >/dev/null || { echo "openssl is needed to generate the secrets." >&2; exit 1; }
umask 077   # .env and its temporary copies are readable by this user only
if [ ! -f .env ]; then
  [ -f .env.example ] || { echo "No .env or .env.example in $(pwd): run this from deploy/." >&2; exit 1; }
  cp .env.example .env
  echo "Created $(pwd)/.env from .env.example."
fi
chmod 600 .env

for key in $SECRETS; do
  value=$(grep "^$key=" .env | tail -n 1 | cut -d= -f2- || true)
  if [ -z "$value" ] || [ "$value" = "change-me" ]; then
    set_value "$key" "$(openssl rand -hex 32)"   # a .env from before this setting existed gets it added
    echo "  $key: generated"
  else
    echo "  $key: kept (already set)"
    if [ ${#value} -lt 32 ] || [[ "$value" == *dev-* ]]; then
      echo "    warning: shorter than 32 characters or contains \"dev-\"; the backend may refuse it." >&2
    fi
  fi
done

if [ -n "$IP_MODE" ]; then
  set_value APP_DOMAIN "$ADDRESS"
  set_value HUB_DOMAIN "$ADDRESS:8081"
  set_value APP_ORIGIN "http://$ADDRESS"
  set_value HUB_ORIGIN "http://$ADDRESS:8081"
  set_value COMPOSE_FILE "docker-compose.yml:docker-compose.ip.yml"
  echo "  No domain name: the site at http://$ADDRESS, the notebooks at http://$ADDRESS:8081"
  echo "  (if that is not the address students use, run again with --ip=<the right one>)."
  echo "  Then: docker compose up -d --build   (a changed address needs that rebuild: the site has it built in)"
elif grep -q "school\.example" .env; then
  echo "Still to do: set APP_DOMAIN, HUB_DOMAIN, APP_ORIGIN and HUB_ORIGIN in deploy/.env to the real addresses,"
  echo "or run this again with --ip to use this server's IP address instead of a domain name."
fi
