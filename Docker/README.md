# Docker / Podman


## Files

- `Dockerfile` builds the AQ image from the repo root build context.
- `docker-compose.yml` runs `aq` and `lnx` (`chillfish8/lnx:0.9.0`).
- `config.docker.tpl.toml` is the Docker-ready config template using container paths `/db`, `/data`, and `/media`.
- `.env.example/.env` configures host paths, ports, workers, server choice, and config file selection.
- `docker-entrypoint.sh` validates configs, generates `asset_hashes.json`, and starts the asgi server.


## Setup

```bash
cd Docker
mkdir -p data/db data/state data/media
cp --no-clobber config.docker.tpl.toml config.toml
cp --no-clobber ../boards.4chan.tpl.toml boards.toml
cp --no-clobber .env.example .env
```

Edit `config.toml` for your archive and edit `.env` for your host paths and options.

The `.env` options include:

- `AQ_DB_DIR`: host directory for the sqlite db, mounted at `/db`.
- `AQ_STATE_DIR`: host directory for `moderation.db` and hidden media, mounted at `/data`.
- `AQ_MEDIA_DIR`: host directory for images/thumbs, mounted at `/media`.
- `AQ_CONFIG_FILE` and `AQ_BOARDS_FILE`: which files in `Docker/` to mount as `/app/config.toml` and `/app/boards.toml`.
- `AQ_BIND` and `AQ_PORT`: host binding and port (the container always listens on `9001`).
- `AQ_WORKERS`: number of server workers.
- `AQ_SERVER`: `hypercorn` or `gunicorn`. This is also a build arg, so rebuild after changing it.
- `LNX_PORT` and `LNX_SUPER_USER_KEY`: LNX admin port on `127.0.0.1` and shared auth key.

In `config.toml`, paths are container paths. If your db is `/media/ritual.db` on the host, set `AQ_DB_DIR=/media` and `database = '/db/ritual.db'`. If media is already served from another URL, set `serve_outside_static = false` and `media_root_path = ''` and point `image_uri`/`thumb_uri` at that URL.


## Run

Docker,

```bash
cd Docker
docker compose up -d --build
```

Rootless Podman,

```bash
cd Docker
podman compose up -d --build
# if `podman compose` is unavailable, install `podman-compose` and run `podman-compose up -d --build`.
```

After startup, load the LNX index once,

```bash
docker compose exec aq ayaseq search index reset
docker compose exec aq ayaseq search load full a b c g
```

Use `podman compose exec ...` instead when running with Podman.
Recreate the container with `up -d --build` after changing `.env` values that affect mounts, ports, or `AQ_SERVER`. A rebuild is required when changing `AQ_SERVER`.


## Incremental LNX updates

Make the script executable once with `chmod +x lnx_incr.sh`, then run `./lnx_incr.sh BOARD [BOARD ...]` from `Docker/`, e.g. `./lnx_incr.sh ck g jp`.

It checks LNX stats on the host (using `LNX_PORT` and `LNX_SUPER_USER_KEY` from `.env`) and runs `ayaseq search load incr` inside the `aq` container. For Podman use `COMPOSE_CMD="podman compose" ./lnx_incr.sh ck g jp`.

Example crontab entry,

```cron
*/10 * * * * /path/to/ayase-quart/Docker/lnx_incr.sh ck g jp >> /tmp/lnx_incr.log 2>&1
```


## Podman notes

- Docker’s `host.docker.internal` maps to Podman’s `host.containers.internal`; use that or the host LAN IP for a DB on the host.
- On SELinux hosts, add `:z` to bind mounts in `docker-compose.yml`, e.g. `./config.toml:/app/config.toml:ro,z`.
- Data directories are created/owned by your user in rootless Podman; make sure they are writable and readable as needed.
- Keep the LNX port bound to `127.0.0.1`; only AQ should reach it.
