#!/bin/bash
# Brings new commits from GitHub main to the projects machine, like scripts/server/autodeploy.sh on the site.
#
# Runs every 5 minutes from olymp-projects-autodeploy.timer as admin. Only outgoing requests to GitHub.
# A new main is taken when it continues the deployed history and every new commit is signed by a key from
# /etc/olymp/allowed_signers or from server-config/allowed_signers of the revision deployed now.
# Then the files in $APP are updated and scripts/server/projects/deploy.sh is run, if the revision has one:
# put there what this server has to do after an update (docker compose and so on).
#
# Log: /var/log/olymp/deploy.log.  Pause: sudo touch /etc/olymp/autodeploy.paused
set -uo pipefail

APP=${OLYMP_APP:-/srv/olymp.oshsu.kg}
REMOTE=${OLYMP_REMOTE:-https://github.com/samat90/olymp.oshsu.kg.git}
SIGNERS=${OLYMP_SIGNERS:-/etc/olymp/allowed_signers}
PAUSED=${OLYMP_PAUSED:-/etc/olymp/autodeploy.paused}
STATE=${OLYMP_AUTODEPLOY_STATE:-/home/admin/.autodeploy}
# The first deploy must continue this commit: an older main is never taken.
BASE=${OLYMP_BASE:-98b687e0686b066e4dce10b8383f7474decbb557}

log() { echo "[$(date '+%F %T')] autodeploy: $*"; }

[ -f "$PAUSED" ] && exit 0
mkdir -p "$STATE"
exec 9> "$STATE/lock"
flock -n 9 || exit 0

[ -d "$APP/.git" ] || git init -q -b main "$APP" || exit 1
G="git -C $APP"
if ! timeout 7200 $G -c http.lowSpeedLimit=1000 -c http.lowSpeedTime=300 \
        fetch -q "$REMOTE" "+refs/heads/main:refs/remotes/origin/main"; then
    log "GitHub is not reachable or the download stalled, will retry"
    exit 0
fi
new=$($G rev-parse refs/remotes/origin/main)
current=$(cat "$STATE/deployed-revision" 2>/dev/null)
[ "$new" = "$current" ] && exit 0
# A lost state file is not a first deploy: go on from the files that are here.
[ -n "$current" ] || current=$($G rev-parse -q --verify "HEAD^{commit}" 2>/dev/null) || current=$BASE
short=${new:0:9}
[ -f "$STATE/refused-$short" ] && exit 0  # already reported

refuse() {
    log "$short refused: $1"
    touch "$STATE/refused-$short"
    exit 1
}

# Keys come from the server and from the deployed revision, never from the new commits.
{
    sed -e '$a\' "$SIGNERS"
    $G show "$current:server-config/allowed_signers" 2>/dev/null
} > "$STATE/allowed_signers"
if ! $G merge-base --is-ancestor "$current" "$new" 2>/dev/null; then
    # A main written anew (one commit in place of the old history) is taken without a deploy when it holds exactly
    # the files of the deployed revision and is signed by a trusted key: nothing changes here.
    if [ "$($G rev-parse "$current^{tree}" 2>/dev/null)" = "$($G rev-parse "$new^{tree}")" ] &&
        $G -c gpg.format=ssh -c gpg.ssh.allowedSignersFile="$STATE/allowed_signers" verify-commit "$new" \
            > /dev/null 2>&1; then
        $G reset -q --soft "$new" 2>/dev/null || true
        echo "$new" > "$STATE/deployed-revision.new" && mv "$STATE/deployed-revision.new" "$STATE/deployed-revision"
        log "main written anew with the same files: $short taken without a deploy"
        exit 0
    fi
    refuse "it does not continue the deployed history"
fi
commits="$($G rev-list --reverse "$current..$new") $new"
for c in $commits; do
    $G -c gpg.format=ssh -c gpg.ssh.allowedSignersFile="$STATE/allowed_signers" verify-commit "$c" \
        > /dev/null 2>&1 || refuse "commit ${c:0:9} is not signed by an allowed key"
done

log "deploying $short: $($G log -1 --format=%s "$new")"
$G reset -q --hard "$new" || { log "could not update the files, will retry"; exit 1; }
hook="$APP/scripts/server/projects/deploy.sh"
if [ -f "$hook" ] && ! bash "$hook"; then
    log "$short: deploy.sh failed, will retry"
    exit 1
fi
echo "$new" > "$STATE/deployed-revision.new" && mv "$STATE/deployed-revision.new" "$STATE/deployed-revision"
log "deployed $short"
