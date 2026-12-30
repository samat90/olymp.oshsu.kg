#!/bin/bash
# Run by scripts/server/projects/autodeploy.sh as admin after the files of a new main are in place: brings the
# «Проекты» stack (hosting/compose.yml) up to date and removes what the update left behind. Safe to run again.
# Fails (and autodeploy retries) when docker is not reachable or the stack does not come up.
set -uo pipefail

HERE=$(cd "$(dirname "$0")/../../.." && pwd)
COMPOSE="$HERE/hosting/compose.yml"
PROJECT=olymphost
WAIT=${OLYMPHOST_WAIT:-600}
CACHE_GB=${OLYMPHOST_COMPOSE_CACHE_GB:-3}

log() { echo "[$(date '+%F %T')] projects deploy: $*"; }

# What this deploy did goes to the site (shown on /projects/admin/ to the owner), so nobody has to log in here.
# The site's address inside the university network is kept on this machine (scripts/server/network.sh).
# shellcheck source=scripts/server/network.sh
. "$HERE/scripts/server/network.sh"
bootstrap_network_projects
load_network
if [ -z "${OLYMP_SITE_URLS:-}" ]; then
    OLYMP_SITE_URLS="https://olymp.oshsu.kg"
    is_ipv4 "${OLYMP_WEB_IP:-}" && OLYMP_SITE_URLS="http://$OLYMP_WEB_IP $OLYMP_SITE_URLS"
fi
export OLYMP_SITE_URLS
SITES=$OLYMP_SITE_URLS
report() {
    local result=$1 text
    text=$(mktemp)
    {
        echo "$(date -u '+%F %T') UTC, $(git -C "$HERE" rev-parse --short HEAD 2> /dev/null), $result"
        echo "--- versions"; docker version --format 'engine {{.Server.Version}}' 2>&1; docker compose version 2>&1
        echo "--- services"; docker compose -p "$PROJECT" -f "$COMPOSE" ps -a 2>&1
        if [ "$result" != ok ]; then
            for s in init postgres mariadb traefik agent netguard; do
                echo "--- $s"; docker compose -p "$PROJECT" -f "$COMPOSE" logs --no-color --tail 30 "$s" 2>&1
            done
            echo "--- disk"; df -h / /var/lib/docker 2>&1
        fi
        [ -s "$SELFTEST_LOG" ] && { echo "--- selftest"; cat "$SELFTEST_LOG"; }
        echo "--- deploy log"; tail -n 80 "${OLYMP_DEPLOY_LOG:-/var/log/olymp/deploy.log}" 2>&1
        echo "--- this run"; tail -n 120 "$RUN_LOG" 2>/dev/null
    } > "$text" 2>&1
    # The site is often being updated by the same push at this very moment: try again for a few minutes.
    local attempt site sent=
    for attempt in 1 2 3 4 5 6 7 8; do
        for site in $SITES; do
            if curl -s -m 30 -o /dev/null -w '%{http_code}' -X POST -H 'Content-Type: text/plain; charset=utf-8' \
                -H "X-Deploy-Result: $result" -H "X-Deploy-Revision: $(git -C "$HERE" rev-parse HEAD 2> /dev/null)" \
                --data-binary "@$text" "${site%/}/projects/agent/vm-report" 2> /dev/null | grep -q '^200$'; then
                sent=1
                break 2
            fi
        done
        sleep "${OLYMPHOST_REPORT_PAUSE:-30}"
    done
    [ -n "$sent" ] || log "the report did not reach the site"
    rm -f "$text"
}

RUN_LOG=$(mktemp)
SELFTEST_LOG=$(mktemp)
trap 'rm -f "$RUN_LOG" "$SELFTEST_LOG"' EXIT
if ! docker info > "$RUN_LOG" 2>&1; then
    log "docker is not available"
    report "no docker"
    exit 1
fi
[ -f "$COMPOSE" ] || { log "no $COMPOSE"; exit 1; }

# The hosting network of an older stack (containers talk freely, no fixed addresses) is made again: everything on it
# goes first. Projects' containers are made again by the agent (always-on ones at once, the rest on a visit), the
# builder by buildx; volumes, images and the agent's state stay.
NET=olymphost-hosting
if docker network inspect "$NET" > /dev/null 2>&1; then
    icc=$(docker network inspect -f '{{index .Options "com.docker.network.bridge.enable_icc"}}' "$NET" 2> /dev/null)
    range=$(docker network inspect -f '{{range .IPAM.Config}}{{.IPRange}}{{end}}' "$NET" 2> /dev/null)
    # An empty range prints as "invalid Prefix".
    if [ "$icc" != false ] || [[ "$range" != */* ]]; then
        log "the hosting network is made again (isolation of the containers)"
        docker stop -t 30 olymphost-agent > /dev/null 2>&1
        docker ps -aq --filter "network=$NET" | xargs -r docker rm -f > /dev/null 2>&1
        docker compose -p "$PROJECT" -f "$COMPOSE" down --remove-orphans --timeout 30 > /dev/null 2>&1
        if docker network inspect "$NET" > /dev/null 2>&1; then
            docker network rm "$NET" > /dev/null 2>&1 || log "the old network could not be removed"
        fi
    fi
fi

before=$(docker image inspect -f '{{.Id}}' olymphost/agent:local 2> /dev/null)
log "starting the stack"
if ! timeout $((WAIT + 600)) docker compose -p "$PROJECT" -f "$COMPOSE" up -d --build --remove-orphans --wait \
        --wait-timeout "$WAIT" > "$RUN_LOG" 2>&1; then
    cat "$RUN_LOG"
    log "the stack did not come up"
    docker compose -p "$PROJECT" -f "$COMPOSE" ps -a 2>&1
    report failed
    exit 1
fi
cat "$RUN_LOG"
docker compose -p "$PROJECT" -f "$COMPOSE" ps --format '{{.Name}} {{.Status}}' 2>&1

# Garbage: untagged images (old builds of our own images among them), the compose build cache over its size.
# Tagged images, containers and volumes stay; base images are never removed.
after=$(docker image inspect -f '{{.Id}}' olymphost/agent:local 2> /dev/null)
[ -n "$before" ] && [ "$before" != "$after" ] && log "agent image updated"
docker image prune -f > /dev/null 2>&1
docker builder prune -f --max-used-space "${CACHE_GB}gb" > /dev/null 2>&1 ||
    docker builder prune -f --keep-storage "${CACHE_GB}gb" > /dev/null 2>&1

# What a hostile project would try, from a project's container and from a build step (olymphost/selftest.py);
# the result is in the report. A failure here is reported, the stack stays up.
result=ok
if ! timeout 600 docker exec olymphost-agent python3 -m olymphost selftest > "$SELFTEST_LOG" 2>&1; then
    result=selftest-failed
    log "selftest failed"
fi
grep -E '^(FAIL|warn)' "$SELFTEST_LOG" 2> /dev/null
docker ps -aq --filter label=olymphost.selftest | xargs -r docker rm -f -v > /dev/null 2>&1
docker image prune -f > /dev/null 2>&1
report "$result"
log "done"
