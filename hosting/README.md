# «Проекты» on the projects machine

Everything that runs the learners' projects on the VM. The site (olymp.oshsu.kg) decides; this side only builds
and runs what the site tells it.

## Parts

- `compose.yml` — the stack (compose project `olymphost`):
  - `traefik` — takes every request on `127.0.0.1:80` from the host's cloudflared tunnel (`oshsu.xyz`,
    `*.oshsu.xyz`). Routes are written by the agent into the `dynamic` volume; one rate limit per host;
    a JSON access log in the `accesslog` volume.
  - `agent` — `agent/olymphost`, Python standard library only. Pairs with the site, syncs with it
    (`judge/utils/hosting/protocol.py` is the spec), builds and runs projects through the docker socket,
    puts idle projects to sleep and wakes them (the catch-all route of Traefik ends in its waker on `:8090`),
    sends metrics, makes the nightly copies.
  - `postgres`, `mariadb` — shared servers; one database and one user per project. Superuser passwords are
    made once by `init` in the `secrets` volume.
  - `netguard` — iptables rules (checked every 5 seconds, made again every minute): containers of the
    `olymphost-hosting` network reach the internet and the VM's DNS resolvers, never 10/8, 172.16/12, 192.168/16,
    100.64/10, 169.254/16 or the VM. Inside the network (`enable_icc` false) only Traefik and the agent open
    connections; a project reaches PostgreSQL and MariaDB on their ports and nothing else (not another project, the
    agent, Traefik or the builder). The services have fixed addresses (`OLYMPHOST_IP_PREFIX`.2–.5), projects and
    the builder get theirs from `OLYMPHOST_IP_RANGE`.
- `templates/` — Dockerfiles of the stacks (react, django, flask, fastapi, php, static, pocketbase); a project
  with its own `Dockerfile` is built with it. Every image listens on `PORT=8080`.

Builds run one at a time in a separate BuildKit container (`buildx` builder `olymphost`) attached to the hosting
network, so the steps of a build are behind the same firewall as the projects.

## Project containers

`olymphost-p<id>`: memory and CPU limits from the site, a pids limit, `no-new-privileges`, docker's seccomp and
AppArmor profiles, all capabilities dropped but those a web server needs to start as root and switch to its user
(CHOWN, DAC_OVERRIDE, FOWNER, FSETID, KILL, SETGID, SETUID, NET_BIND_SERVICE), no docker socket, no host folders,
file and core limits, logs capped, volume `olymphost-data-<id>` at `/data` (also `/app/instance` for Flask). Environment: the user's
variables, then `PORT`, `DATABASE_URL`, `DB_HOST`, `DB_PORT`, `DB_NAME`, `DB_USER`, `DB_PASSWORD`, `OLYMP_HOST`,
`OLYMP_URL`, `OLYMP_HOSTS`. The three newest successful images are kept for rollback.

## Against hostile projects

- Builds: one at a time in the builder container (pids limit, memory and CPU caps), without host network or
  privileged steps (no entitlements are given), a time limit, the repository up to 1 GB, the image up to
  `max_image_mb`; a build stops when the VM's disk is almost full.
- Disk: every 2 minutes the space of each project (its container, its data volume, the anonymous volumes of its
  image) is checked against its limit; when the VM's disk is almost full, the project that grew the most stops.
- CPU: a project at its CPU limit for 30 minutes without visitors is stopped (mining). The admin blocks a project at
  once from the administrator's page; the visitors then see «Проект заблокирован».
- What goes to the site (build logs, the projects' logs, errors) passes `olymphost/redact.py`: no private or tailnet
  addresses, folders of the agent or docker, tokens. Visitors of a project that is down, broken or blocked get a
  short page of the waker (503, never 502 or 504, which Cloudflare answers with its own page), nothing else.
- `python3 -m olymphost selftest` tries all of this from a project's container and from a build step; the VM's
  deploy runs it after every update and its result is in the deploy report on `/projects/admin/`.

## State

Docker volumes only: `state` (agent id and key, settings from the site, one JSON file per project), `backups`
(`nightly/p<id>` — one copy of each database, `archive/p<id>`), `pgdata`, `mariadb`, `secrets`. The app folder
can be replaced at any time.

## First start

1. The VM's auto-deploy runs `scripts/server/projects/deploy.sh`, which starts the stack.
2. The agent log shows its fingerprint: `docker logs olymphost-agent | grep fingerprint`
   (or `docker exec olymphost-agent python3 -m olymphost fingerprint`).
3. Allow the agent on the site's administrator page when the fingerprint there is the same. The site also checks
   `https://<domain>/.well-known/olymp-agent`.

Nightly at 03:30 Bishkek time: database dumps, PocketBase data, image and build cache clean-up, access log cut.

## Settings (environment of `docker compose`)

`OLYMP_SITE_URLS` (default: the site's address inside the university network from `/home/admin/.olymp/network.env`, then `https://olymp.oshsu.kg`; the site overrides them),
`OLYMPHOST_SUBNET` (`172.30.0.0/16`), `OLYMPHOST_IP_PREFIX` (`172.30.0`), `OLYMPHOST_IP_RANGE` (`172.30.128.0/17`), `OLYMPHOST_HTTP_PORT` (`80`), `OLYMPHOST_DNS` (empty: the VM's resolvers),
`OLYMPHOST_BUILDER` (empty: docker's own builder), `OLYMPHOST_EXTRA_CA` (a certificate bundle for networks that
intercept TLS).

## Tests

    bash scripts/dev/test_hosting_agent.sh       # unit tests, script syntax
    bash hosting/agent/tests/integration.sh      # the real stack on local docker, then removed
