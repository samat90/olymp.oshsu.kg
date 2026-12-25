#!/bin/bash
# Deploys new commits from GitHub without logging in to the server.
#
# Runs every few minutes from olymp-autodeploy.timer as admin on olymp.oshsu.kg. The server only
# makes outgoing requests to GitHub; nothing is opened to the outside. A new commit on GitHub
# main is deployed when all of these hold:
#   - the commit is signed by a key listed in /etc/olymp/allowed_signers or in server-config/allowed_signers
#     of the deployed revision (git SSH signatures);
#   - it continues the deployed history (a rewritten or force-pushed main is refused);
#   - no olympiad is running right now (the deploy waits until it ends);
#   - GitHub Actions has passed. A failed run skips the commit; a running one is waited for. When the GitHub
#     API cannot be asked at all (network, rate limit) for OLYMP_CI_WAIT_UNREACHABLE (15 minutes) in a row,
#     the signed commit goes out without CI; a run that hangs or gives no answer goes out after 60 / 30
#     minutes. So only an explicit red CI blocks a deploy, and a fault on GitHub never stops updates for good.
# Then scripts/deploy.sh makes a backup, updates the code, applies migrations and restarts the site.
# If the site does not come back, the old code is restored (the database stays as it is).
#
# Every deploy, rollback and skip is also written as one JSON line to $APP/.deploy-history.jsonl (shown to
# administrators at /<admin>/deploy-status/) and, if GITHUB_STATUS_TOKEN is set in /etc/olymp-monitor.env,
# as a commit status "olymp-deploy" on GitHub.
#
# Log: /var/log/olymp/deploy.log. Telegram (optional): /etc/olymp-monitor.env, as healthcheck.sh.
# Deploy by hand now:  sudo systemctl start olymp-autodeploy
# Pause auto-deploy:   sudo touch /etc/olymp/autodeploy.paused
# Dry run (no fetch, no deploy, prints the CI decision for GitHub main as last fetched):
#   OLYMP_AUTODEPLOY_DRY_RUN=1 OLYMP_AUTODEPLOY_STATE=$(mktemp -d) OLYMP_DEPLOY_CI_STATUS=/tmp/ci.json #   OLYMP_DEPLOY_HISTORY=/tmp/h.jsonl bash scripts/server/autodeploy.sh
set -uo pipefail

APP=${OLYMP_APP:-/var/www/olymp.oshsu.kg}
REPO=${OLYMP_REPO:-/home/admin/olymp.git}
REMOTE=${OLYMP_REMOTE:-https://github.com/samat90/olymp.oshsu.kg.git}
SIGNERS=${OLYMP_SIGNERS:-/etc/olymp/allowed_signers}
PAUSED=${OLYMP_PAUSED:-/etc/olymp/autodeploy.paused}
STATE=${OLYMP_AUTODEPLOY_STATE:-/home/admin/.autodeploy}
HISTORY=${OLYMP_DEPLOY_HISTORY:-$APP/.deploy-history.jsonl}
GH_REPO=${OLYMP_GH_REPO:-samat90/olymp.oshsu.kg}
GH_API=${OLYMP_GH_API:-https://api.github.com}
BACKUP_ROOT=${OLYMP_BACKUPS:-/var/backups/olymp/deploy}
# Optional read-only GitHub token (60 API requests an hour without it, shared by the whole university NAT;
# 5000 with it). One line, readable by admin only: sudo install -o root -g admin -m 640 ... (docs, section 9).
GH_TOKEN_FILE=${OLYMP_GH_TOKEN_FILE:-/etc/olymp/github-token}
# The last CI answer, for the administrators' deploy-status page.
CI_STATUS=${OLYMP_DEPLOY_CI_STATUS:-$APP/.deploy-ci.json}
DRY_RUN=${OLYMP_AUTODEPLOY_DRY_RUN:-}
[ -f /etc/olymp-monitor.env ] && . /etc/olymp-monitor.env

log() { echo "[$(date '+%F %T')] autodeploy: $*"; }
notify() {
    log "$1"
    if [ -n "${TELEGRAM_TOKEN:-}" ] && [ -n "${TELEGRAM_CHAT:-}" ]; then
        curl -s -m 15 "https://api.telegram.org/bot$TELEGRAM_TOKEN/sendMessage" \
            --data-urlencode "chat_id=$TELEGRAM_CHAT" --data-urlencode "text=olymp.oshsu.kg: $1" > /dev/null || true
    fi
}

# record RESULT COMMIT SUBJECT SECONDS ERROR: one JSON line into the history file, and a GitHub commit status
# when a token is configured. Never fails the deploy.
record() {
    local result=$1 commit=$2 subject=$3 secs=$4 err=${5:-}
    python3 - "$HISTORY" "$result" "$commit" "$subject" "$secs" "$err" <<'PY' 2>/dev/null || log "WARN: could not write the deploy history"
import json, sys, time
path, result, commit, subject, secs, err = sys.argv[1:7]
row = {'time': time.strftime('%Y-%m-%d %H:%M:%S'), 'commit': commit[:9], 'full_commit': commit,
       'result': result, 'seconds': int(secs or 0), 'subject': subject, 'error': err[-1500:]}
try:
    lines = open(path, encoding='utf-8').read().splitlines()[-199:]
except OSError:
    lines = []
lines.append(json.dumps(row, ensure_ascii=False))
open(path, 'w', encoding='utf-8').write('\n'.join(lines) + '\n')
PY
    chmod 644 "$HISTORY" 2>/dev/null || true
    if [ -n "${GITHUB_STATUS_TOKEN:-}" ]; then
        local state=success
        case "$result" in ok) state=success ;; rolled_back|skipped_ci_red|refused) state=failure ;; esac
        local payload
        payload=$(python3 -c 'import json, sys; print(json.dumps({"state": sys.argv[1], "context": "olymp-deploy", "description": sys.argv[2][:140]}))' \
            "$state" "${result}: ${err:-$subject}" 2>/dev/null) || payload=
        if [ -n "$payload" ]; then
            curl -s -m 20 -o /dev/null -X POST -H "Authorization: Bearer $GITHUB_STATUS_TOKEN" \
                -H "Accept: application/vnd.github+json" -d "$payload" \
                "$GH_API/repos/$GH_REPO/statuses/$commit" || true
        fi
    fi
}

# ci_state COMMIT: prints red, green, pending, unknown or unreachable, from GitHub Actions check runs and
# commit statuses. "unreachable": the API could not be asked (network, rate limit); "unknown": it answered,
# but proves nothing (no CI yet, a cancelled run). A job that failed without running a single step (account
# locked for billing, no runners) is not red: the code was never tested.
# Requests carry the token when $GH_TOKEN_FILE is readable and are conditional (ETag, kept in
# $STATE/gh-cache): an unchanged answer is a 304 that a token does not pay for. After a rate-limit answer the
# API is left alone until the reset time GitHub gave ($STATE/gh-ratelimit). The remaining limit goes to
# $STATE/gh-rate for the status page.
ci_state() {
    python3 - "$GH_API" "$GH_REPO" "$1" "$GH_TOKEN_FILE" "$STATE" <<'PY' 2>/dev/null || echo unknown
import hashlib, json, os, sys, time, urllib.error, urllib.request
api, repo, sha, token_file, state_dir = sys.argv[1:6]
cache = os.path.join(state_dir, 'gh-cache')
limit_file = os.path.join(state_dir, 'gh-ratelimit')
try:
    token = open(token_file, encoding='utf-8').read().strip()
except OSError:
    token = ''


class Unreachable(Exception):
    pass


def save_rate(headers):
    remaining, reset = headers.get('X-RateLimit-Remaining'), headers.get('X-RateLimit-Reset')
    if remaining is not None:
        with open(os.path.join(state_dir, 'gh-rate'), 'w') as f:
            json.dump({'remaining': int(remaining), 'reset': int(reset or 0), 'token': bool(token)}, f)


def get(path):
    try:
        if time.time() < float(open(limit_file).read()):
            raise Unreachable('rate limit')
    except (OSError, ValueError):
        pass
    key = os.path.join(cache, hashlib.sha1(path.encode()).hexdigest())
    headers = {'Accept': 'application/vnd.github+json', 'User-Agent': 'olymp-autodeploy'}
    if token:
        headers['Authorization'] = 'Bearer ' + token
    try:
        etag, body = open(key + '.etag').read(), open(key + '.json', encoding='utf-8').read()
        headers['If-None-Match'] = etag
    except OSError:
        etag = body = None
    try:
        resp = urllib.request.urlopen(urllib.request.Request(api + path, headers=headers), timeout=20)
    except urllib.error.HTTPError as e:
        save_rate(e.headers)
        if e.code == 304 and body is not None:
            return json.loads(body)
        if e.code in (403, 429) and (e.headers.get('X-RateLimit-Remaining') == '0' or e.headers.get('Retry-After')):
            reset = float(e.headers.get('X-RateLimit-Reset') or 0) or time.time() + float(e.headers.get('Retry-After') or 600)
            with open(limit_file, 'w') as f:
                f.write(str(reset))
            raise Unreachable('rate limit')
        if e.code == 401 or e.code >= 500 or e.code in (403, 429):
            raise Unreachable('HTTP %d' % e.code)
        raise
    except OSError as e:  # network, DNS, timeout
        raise Unreachable(str(e))
    save_rate(resp.headers)
    data = resp.read().decode('utf-8')
    if resp.headers.get('ETag'):
        os.makedirs(cache, exist_ok=True)
        with open(key + '.json', 'w', encoding='utf-8') as f:
            f.write(data)
        with open(key + '.etag', 'w') as f:
            f.write(resp.headers['ETag'])
    return json.loads(data)


try:
    runs = get('/repos/%s/commits/%s/check-runs?per_page=100' % (repo, sha)).get('check_runs')
    # CI is GitHub Actions (check runs). Older commit statuses are asked only with a token: without one the
    # whole university shares 60 requests an hour, and this halves what each run spends.
    state = None
    if token:
        try:
            state = get('/repos/%s/commits/%s/status' % (repo, sha)).get('state')
        except Exception:
            pass
    if runs is None:
        print('unknown'); sys.exit()
    red = state in ('failure', 'error')
    for r in runs:
        if r.get('conclusion') in ('failure', 'timed_out', 'startup_failure'):
            try:
                steps = get('/repos/%s/actions/jobs/%s' % (repo, r['id'])).get('steps') or []
            except Exception:
                steps = []  # cannot tell: do not block
            if any(st.get('conclusion') == 'failure' for st in steps) or r.get('conclusion') == 'timed_out':
                red = True
    if red:
        print('red')
    elif any(r.get('status') != 'completed' for r in runs):
        print('pending')
    elif any(r.get('conclusion') == 'cancelled' for r in runs):
        print('unknown')  # nothing was proved either way
    elif runs:
        print('green')
    else:
        print('unknown')
except Unreachable:
    print('unreachable')
except Exception:
    print('unknown')
PY
}

# ci_gate SHORT CI_STATE NOW: prints deploy, wait or skip. NOW is in seconds. The first time a commit has to
# wait is remembered in $STATE; tested by scripts/dev/test_autodeploy.sh. An unreachable API is counted from
# its first failure in a row, whatever commit was waiting: new pushes during an outage must not restart it.
# --- ci gate ---
ci_gate() {
    local ci=$2 now=$3 seen="$STATE/ci-wait-$1" down="$STATE/ci-unreachable-since" since limit
    if [ "$ci" = unreachable ]; then
        since=$(cat "$down" 2>/dev/null)
        case "$since" in
            ''|*[!0-9]*) since=$now; echo "$now" > "$down" ;;
        esac
        if [ $(( now - since )) -ge "${OLYMP_CI_WAIT_UNREACHABLE:-900}" ]; then echo deploy; else echo wait; fi
        return
    fi
    rm -f "$down"
    case "$ci" in
        red) echo skip; return ;;
        green) echo deploy; return ;;
    esac
    since=$(cat "$seen" 2>/dev/null)
    case "$since" in
        ''|*[!0-9]*) since=$now; echo "$now" > "$seen" ;;
    esac
    limit=${OLYMP_CI_WAIT_UNKNOWN:-1800}
    if [ "$ci" = pending ]; then limit=${OLYMP_CI_WAIT_PENDING:-3600}; fi
    if [ $(( now - since )) -ge "$limit" ]; then echo deploy; else echo wait; fi
}
# --- end of ci gate ---

# --- signatures ---
# Prints the first commit of OLD..NEW (oldest first) that is not signed by a key from the file SIGNERS,
# nothing when every one is. All of them are checked, not only the newest: an unsigned commit under a signed
# one would be deployed together with it.
first_unsigned() {  # first_unsigned SIGNERS OLD NEW
    local c
    for c in $($G rev-list --reverse "$2..$3"); do
        if ! $G -c gpg.format=ssh -c gpg.ssh.allowedSignersFile="$1" verify-commit "$c" >/dev/null 2>&1; then
            echo "$c"
            return
        fi
    done
}
# A main that was written anew (one commit in place of the old history) is taken without a deploy when it holds
# exactly the files of the deployed revision and is signed by a trusted key: nothing changes on the site.
same_files() {  # same_files SIGNERS OLD NEW
    [ "$($G rev-parse "$2^{tree}")" = "$($G rev-parse "$3^{tree}")" ] &&
        $G -c gpg.format=ssh -c gpg.ssh.allowedSignersFile="$1" verify-commit "$3" >/dev/null 2>&1
}
# --- end of signatures ---

# write_ci_status COMMIT CI GATE: the last CI answer and the GitHub request limit, for the deploy-status page.
write_ci_status() {
    python3 - "$CI_STATUS" "$1" "$2" "$3" "$STATE" "$GH_TOKEN_FILE" <<'PY' 2>/dev/null || true
import json, os, sys, time
path, commit, ci, gate, state_dir, token_file = sys.argv[1:7]
def read(name):
    try:
        return open(os.path.join(state_dir, name)).read().strip()
    except OSError:
        return ''
since = read('ci-unreachable-since')
try:
    rate = json.loads(read('gh-rate') or '{}')
except ValueError:
    rate = {}
row = {'time': time.strftime('%Y-%m-%d %H:%M:%S'), 'commit': commit[:9], 'ci': ci, 'gate': gate,
       'token': os.access(token_file, os.R_OK), 'unreachable_since': int(since) if since.isdigit() else None,
       'rate_remaining': rate.get('remaining'), 'rate_reset': rate.get('reset')}
with open(path, 'w', encoding='utf-8') as f:
    json.dump(row, f)
PY
}

# Keys of the olympiads going on right now. A contest open for longer than OLYMP_LONG_CONTEST_HOURS
# (default 48) is a training or practice contest: it does not hold back updates, otherwise one forgotten
# month-long contest would stop every deploy. If the database cannot be asked, nothing is printed (a
# broken site must still get its fix), only a warning in the log.
# "shell -v 0": since Django 5.2 the shell prints "N objects imported automatically" first, and that line
# read as an olympiad key held back every deploy after 13.12.2026.
running_olympiads() {
    (cd "$APP" && venv/bin/python manage.py shell -v 0 -c "
from datetime import timedelta
from django.db.models import F
from django.utils import timezone
from judge.models import Contest
now = timezone.now()
qs = Contest.objects.filter(start_time__lte=now, end_time__gt=now,
                            end_time__lte=F('start_time') + timedelta(hours=${OLYMP_LONG_CONTEST_HOURS:-48}))
print(','.join(qs.values_list('key', flat=True)))" 2>/dev/null) || log "WARN: could not check for running olympiads" >&2
}

# PINs of the quiz games being played right now (hosted or auto, not solo): a restart in the middle of a
# game turns every phone into "no network" for half a minute (seen 01.12 and 02.12.2026). The rule is
# judge.utils.quiz_game.running_games (the solo screen uses it too): a game left open with no
# phase change for 15 minutes does not hold back updates. Like running_olympiads, a database that cannot be
# asked prints nothing.
running_quizzes() {
    (cd "$APP" && venv/bin/python manage.py shell -v 0 -c "
from judge.utils.quiz_game import running_games
print(','.join(running_games().values_list('pin', flat=True)[:20]))" 2>/dev/null) || log "WARN: could not check for running quizzes" >&2
}

[ -f "$PAUSED" ] && exit 0
mkdir -p "$STATE"
exec 9> "$STATE/lock"
flock -n 9 || exit 0

G="git --git-dir=$REPO"
# The link into the university network is slow (10-60 KB/s in November 2026) and long downloads are cut
# after about 20 minutes, so keep every push small (scripts/dev/pre-push warns above 5 MB). A bigger push
# is brought in over the university network instead (docs/OBSLUZHIVANIE-2026-11.md, "Большой коммит").
# Give the download its own generous limit, give up when it stalls for 5 minutes, and log how long it took.
fetch_start=$(date +%s)
if [ -n "$DRY_RUN" ]; then
    log "dry run: no fetch, using GitHub main as fetched last time"
elif ! timeout "${OLYMP_FETCH_TIMEOUT:-7200}" $G -c http.lowSpeedLimit=1000 -c http.lowSpeedTime=300 \
        fetch -q "$REMOTE" "+refs/heads/main:refs/remotes/origin/main"; then
    log "GitHub is not reachable or the download stalled (after $(( $(date +%s) - fetch_start )) s), will retry"
    # An interrupted download leaves its partial pack behind (10-15 MB each time); only this run fetches
    # (flock above), so every leftover is garbage now.
    find "$REPO/objects/pack" -maxdepth 1 -name 'tmp_pack_*' -delete 2>/dev/null
    exit 0
fi
fetch_secs=$(( $(date +%s) - fetch_start ))
[ "$fetch_secs" -gt 60 ] && log "fetch from GitHub took $fetch_secs s"
new=$($G rev-parse refs/remotes/origin/main)
current=$(cat "$APP/.deployed-revision" 2>/dev/null || $G rev-parse main)
if [ -n "$DRY_RUN" ] && [ "$new" = "$current" ]; then
    log "dry run: ${new:0:9} is deployed already, asking about its CI anyway"
    current=$($G rev-parse "$new^")
fi
if [ "$new" = "$current" ]; then
    # Nothing to deploy: use the quiet time to add new problem sets (only when no olympiad is running,
    # the tests are generated on the judge machine).
    # Files of the judge machine (executors, its systemd units) that waited for a quiet moment.
    bash "$APP/scripts/server/sync_judge.sh" 2>&1 | grep -v "no SSH access" || true
    # Problem sets: every problemsets/<set> with a build.py and every sealed set (content/problemsets).
    private=${OLYMP_CONTENT_PRIVATE:-/home/admin/content-private}/problemsets
    bash "$APP/scripts/server/unseal_content.sh" || log "WARN: some sealed content could not be opened"
    open_sets=$(cd "$APP/problemsets" 2>/dev/null && find . -mindepth 2 -maxdepth 2 -name build.py | sed 's|^\./||; s|/build\.py$||' | sort | tr '\n' ' ')
    sealed_sets=$(cd "$APP/content/problemsets" 2>/dev/null && find . -maxdepth 1 -type f -name '*.sealed' | sed 's|^\./||; s|\.sealed$||' | sort | tr '\n' ' ')
    sets=${OLYMP_PROBLEMSETS:-$open_sets $sealed_sets}
    pending=0
    for set in $sets; do
        # The unpacked copy wins: deploy.sh checks files out over the old tree, so a set removed from git
        # stays in $APP/problemsets as it was.
        dir=$private/$set
        [ -d "$dir" ] || dir=$APP/problemsets/$set
        [ -d "$dir" ] && ! bash "$APP/scripts/server/problemset_done.sh" "$dir" \
            "/home/admin/problemsets/$set.done" && pending=1
    done
    if [ "$pending" = 1 ]; then
        busy=$(running_olympiads 2>/dev/null)
        if [ -z "$busy" ]; then
            # shellcheck disable=SC2086  # one word per set
            bash "$APP/scripts/server/import_problemsets.sh" $sets
        fi
    fi
    exit 0
fi

short=${new:0:9}
refused="$STATE/refused-$short"
[ -f "$refused" ] && exit 0  # already reported

if ! $G merge-base --is-ancestor "$current" "$new"; then
    { sed -e '$a\' "$SIGNERS" 2>/dev/null; $G show "$current:server-config/allowed_signers" 2>/dev/null; } \
        > "$STATE/allowed_signers"
    if same_files "$STATE/allowed_signers" "$current" "$new"; then
        $G update-ref refs/heads/main "$new"
        echo "$new" > "$APP/.deployed-revision"
        notify "main переписан, файлы те же: $short принят без выката"
        record ok "$new" "$($G log -1 --format=%s "$new")" 0 ""
        exit 0
    fi
    notify "коммит $short не продолжает выкаченную историю (main переписан?), не выкатываю"
    record refused "$new" "$($G log -1 --format=%s "$new")" 0 "not a continuation of the deployed history"
    touch "$refused"
    exit 1
fi
# Trusted keys: the server's own list plus server-config/allowed_signers of the revision that is deployed now.
# The second list is read from the deployed revision, never from the new commit, so a key becomes trusted
# only when a commit signed by an already trusted key has put it there and has been deployed.
{
    sed -e '$a\' "$SIGNERS" 2>/dev/null
    $G show "$current:server-config/allowed_signers" 2>/dev/null
} > "$STATE/allowed_signers"
unsigned=$(first_unsigned "$STATE/allowed_signers" "$current" "$new")
if [ -n "$unsigned" ]; then
    $G -c gpg.format=ssh -c gpg.ssh.allowedSignersFile="$STATE/allowed_signers" verify-commit "$unsigned" \
        > "$STATE/verify.txt" 2>&1
    if [ "$unsigned" = "$new" ]; then
        notify "коммит $short не подписан разрешённым ключом, не выкатываю"
    else
        notify "в выкатке $short есть коммит ${unsigned:0:9} без разрешённой подписи, не выкатываю"
    fi
    cat "$STATE/verify.txt"
    record refused "$new" "$($G log -1 --format=%s "$new")" 0 "not signed by an allowed key"
    touch "$refused"
    exit 1
fi

running=$(running_olympiads)
if [ -n "$running" ]; then
    log "olympiad running ($running), deploy of $short postponed"
    exit 0
fi
quizzes=$(running_quizzes)
if [ -n "$quizzes" ]; then
    log "quiz game in progress (PIN $quizzes), deploy of $short postponed"
    exit 0
fi

subject=$($G log -1 --format=%s "$new")
ci=$(ci_state "$new")
gate=$(ci_gate "$short" "$ci" "$(date +%s)")
write_ci_status "$new" "$ci" "$gate"
if [ -n "$DRY_RUN" ]; then
    log "dry run: CI of $short: $ci, decision: $gate"
    exit 0
fi
if [ "$gate" = wait ]; then
    log "CI of $short: $ci, waiting for it before the deploy"
    exit 0
fi
if [ "$gate" = skip ]; then
    # Looked at again every run: re-running the failed CI jobs to green (or a newer commit) lets the deploy through.
    if [ ! -f "$STATE/ci-red-$short" ]; then
        notify "CI для коммита $short красный, не выкатываю (ждём исправления): $subject"
        record skipped_ci_red "$new" "$subject" 0 "GitHub Actions failed for this commit"
        touch "$STATE/ci-red-$short"
    fi
    exit 0
fi
if [ "$ci" = unreachable ]; then
    notify "GitHub API не отвечает больше $(( ${OLYMP_CI_WAIT_UNREACHABLE:-900} / 60 )) мин (сеть или лимит запросов), выкатываю подписанный коммит $short без CI"
elif [ "$ci" != green ]; then
    notify "CI для коммита $short так и не дал ответа ($ci), выкатываю после ожидания"
fi
log "CI of $short: $ci"
rm -f "$STATE"/ci-wait-* "$STATE/ci-unreachable-since"

log "deploying $short: $subject"
# Run copies: deploy.sh replaces the files of the running scripts.
$G show "$new:scripts/deploy.sh" > "$STATE/deploy.sh"
cp "$APP/scripts/rollback.sh" "$STATE/rollback.sh"
$G update-ref refs/heads/main "$new"
deploy_start=$(date +%s)
bash "$STATE/deploy.sh" main 2>&1 | tee "$STATE/deploy-last.log"
rc=${PIPESTATUS[0]}
deploy_secs=$(( $(date +%s) - deploy_start ))
if [ "$rc" = 0 ]; then
    rm -f "$STATE"/failed-"$short" "$STATE/ci-red-$short"
    notify "выкачено $short: $subject"
    record ok "$new" "$subject" "$deploy_secs" ""
else
    # What went wrong, for the history: the last lines of the deploy output (a failed migration says so).
    err=$(tail -n 12 "$STATE/deploy-last.log" | tr -d '\r' | tr '\n' '|')
    # The newest backup by its stamp; deploy.sh keeps it in admin's home when $BACKUP_ROOT cannot be made.
    backup=$(ls -1d "$BACKUP_ROOT"/*/ "${OLYMP_BACKUPS_FALLBACK:-$HOME/olymp-deploy-backups}"/*/ 2>/dev/null |
        awk -F/ '{print $(NF-1) " " $0}' | sort | tail -n 1 | cut -d' ' -f2-)
    if grep -q "MIGRATION FAILED" "$STATE/deploy-last.log"; then
        notify "миграции $short не применились, возвращаю прежний код из $backup (упавшая миграция откатилась транзакцией, ранее применённые остались; базу целиком не трогаю)"
    else
        notify "выкат $short не удался, возвращаю прежний код из $backup"
    fi
    $G update-ref refs/heads/main "$current"
    bash "$STATE/rollback.sh" "$backup"
    echo "$current" > "$APP/.deployed-revision"
    record rolled_back "$new" "$subject" "$(( $(date +%s) - deploy_start ))" "$err"
    # A failure can be passing (the slow link broke a download): try the same commit up to 3 times,
    # then wait for a new commit.
    tries=$(( $(cat "$STATE/failed-$short" 2>/dev/null || echo 0) + 1 ))
    echo "$tries" > "$STATE/failed-$short"
    if [ "$tries" -ge "${OLYMP_DEPLOY_TRIES:-3}" ]; then
        notify "коммит $short не выкатился $tries раза, жду нового коммита"
        touch "$refused"
    fi
    exit 1
fi
