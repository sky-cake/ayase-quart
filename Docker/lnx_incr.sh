#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")"

if [ -f .env ]; then
  set -a
  . ./.env
  set +a
fi

LNX_PORT="${LNX_PORT:-8000}"
LNX_SUPER_USER_KEY="${LNX_SUPER_USER_KEY:-change-me-lnx-key}"

if [ "$#" -eq 0 ]; then
  echo "Usage: $0 BOARD [BOARD ...]" >&2
  exit 1
fi
BOARDS=("$@")

if curl -fsS -H "Authorization: ${LNX_SUPER_USER_KEY}" "http://127.0.0.1:${LNX_PORT}/indexes/posts/stats" | grep -q '"status":200'; then
  IFS=' ' read -r -a COMPOSE <<< "${COMPOSE_CMD:-docker compose}"
  "${COMPOSE[@]}" exec -T aq ayaseq search load incr "${BOARDS[@]}"
else
  echo "LNX is not ready at http://127.0.0.1:${LNX_PORT}" >&2
  exit 1
fi
