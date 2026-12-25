#!/bin/sh
set -eu

if [ ! -f /app/config.toml ]; then
  cat >&2 <<'EOF'
ERROR: /app/config.toml not found.

Check AQ_CONFIG_FILE in Docker/.env and create the selected file from the Docker example (on the Docker host):
    cd Docker
    cp --no-clobber config.docker.tpl.toml config.toml

If Docker created a directory with that filename, remove it first:
    rmdir config.toml
EOF
  exit 1
fi

if [ ! -f /app/boards.toml ]; then
  cat >&2 <<'EOF'
ERROR: /app/boards.toml not found.

Check AQ_BOARDS_FILE in Docker/.env and create the selected file from a boards template (or your own boards file) on the Docker host:
    cd Docker
    cp --no-clobber ../boards.4chan.tpl.toml boards.toml
EOF
  exit 1
fi

# generate js integrity hashes in the working directory, /app
ayaseq prep hashjs >/dev/null

if [ "$#" -eq 0 ]; then
  ayaseq check
  case "${AQ_SERVER:-hypercorn}" in
    hypercorn)
      if ! command -v hypercorn >/dev/null 2>&1; then
        echo "ERROR: hypercorn is not installed in this image. Rebuild with AQ_SERVER=hypercorn using: docker compose up -d --build" >&2
        exit 1
      fi
      set -- hypercorn -w "${AQ_WORKERS:-3}" -b 0.0.0.0:9001 ayase_quart.main:app
      ;;
    gunicorn)
      if ! command -v gunicorn >/dev/null 2>&1; then
        echo "ERROR: gunicorn is not installed in this image. Rebuild with AQ_SERVER=gunicorn using: docker compose up -d --build" >&2
        exit 1
      fi
      set -- gunicorn ayase_quart.main:app --bind 0.0.0.0:9001 --worker-class asgi --asgi-loop uvloop --workers "${AQ_WORKERS:-3}" --asgi-lifespan on
      ;;
    *)
      echo "ERROR: unknown AQ_SERVER '${AQ_SERVER}'. Use 'hypercorn' or 'gunicorn'." >&2
      exit 1
      ;;
  esac
fi

exec "$@"
