#!/usr/bin/env bash
# Create deploy/.env from .env.example and give every secret that is still unset (empty or
# "change-me") a new value from `openssl rand -hex 32`. Secrets that already have a value are kept:
# a new POSTGRES_PASSWORD or JUPYTERHUB_CRYPT_KEY breaks a server that is already running.
# Usage: bash make-env.sh [deploy folder]   (default: the current folder; safe to run again)
set -euo pipefail
cd "${1:-.}"
SECRETS="OAUTH_CLIENT_SECRET PLATFORM_HUB_API_TOKEN JUPYTERHUB_CRYPT_KEY POSTGRES_PASSWORD GRADER_TOKEN"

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
    new=$(openssl rand -hex 32)
    if grep -q "^$key=" .env; then
      awk -v k="$key" -v v="$new" 'index($0, k "=") == 1 { print k "=" v; next } { print }' .env > .env.tmp
      mv .env.tmp .env
    else
      echo "$key=$new" >> .env   # a .env from before this setting existed
    fi
    echo "  $key: generated"
  else
    echo "  $key: kept (already set)"
    if [ ${#value} -lt 32 ] || [[ "$value" == *dev-* ]]; then
      echo "    warning: shorter than 32 characters or contains \"dev-\"; the backend may refuse it." >&2
    fi
  fi
done

if grep -q "school\.example" .env; then
  echo "Still to do: set APP_DOMAIN, HUB_DOMAIN, APP_ORIGIN and HUB_ORIGIN in deploy/.env to the real addresses."
fi
