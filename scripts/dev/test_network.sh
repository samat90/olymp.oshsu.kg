#!/bin/bash
# Tests of scripts/server/network.sh and of the files that take the machines' addresses from it: the addresses
# come from a file on the machine, its first version is written from the settings already installed there,
# and the installed files get them filled in.
#
#   bash scripts/dev/test_network.sh
set -uo pipefail

ROOT=$(cd "$(dirname "$0")/../.." && pwd)
T=$(mktemp -d)
trap 'rm -rf "$T"' EXIT
failed=0
check() {  # check NAME COMMAND
    if ! eval "$2"; then
        echo "FAIL: $1"
        failed=1
    fi
}

# shellcheck source=scripts/server/network.sh
. "$ROOT/scripts/server/network.sh"

# The web machine's first deploy: nginx and fail2ban as they are installed now.
mkdir -p "$T/root/etc/nginx/sites-enabled" "$T/root/etc/fail2ban/jail.d"
cat > "$T/root/etc/nginx/sites-enabled/olymp.oshsu.kg" <<'EOF'
set_real_ip_from 10.20.30.178;
    location /runner/ {
        proxy_pass http://10.20.30.227:9910/;
EOF
echo "ignoreip = 127.0.0.1/8 ::1 10.20.30.226 10.20.30.227" > "$T/root/etc/fail2ban/jail.d/olymp.local"
NETWORK_FILE="$T/home/.olymp/network.env"
OLYMP_SYSTEM_ROOT="$T/root" SUDO="" bootstrap_network_web
check "the web machine's addresses are written" \
    '[ "$(cat "$NETWORK_FILE")" = "$(printf "OLYMP_WEB_IP=10.20.30.226\nOLYMP_JUDGE_IP=10.20.30.227\nOLYMP_PROXY_IP=10.20.30.178")" ]'
check "the file is the owner's alone" '[ "$(stat -c %a "$NETWORK_FILE")" = 600 ]'
echo "set_real_ip_from 10.99.99.99;" > "$T/root/etc/nginx/sites-enabled/olymp.oshsu.kg"
OLYMP_SYSTEM_ROOT="$T/root" SUDO="" bootstrap_network_web
check "an existing file is never changed" 'grep -qx OLYMP_PROXY_IP=10.20.30.178 "$NETWORK_FILE"'

unset OLYMP_WEB_IP OLYMP_JUDGE_IP OLYMP_PROXY_IP
load_network
check "the addresses are loaded" '[ "$OLYMP_WEB_IP $OLYMP_JUDGE_IP $OLYMP_PROXY_IP" = "10.20.30.226 10.20.30.227 10.20.30.178" ]'
OLYMP_JUDGE_IP=10.0.0.9
load_network
check "the environment wins over the file" '[ "$OLYMP_JUDGE_IP" = 10.0.0.9 ]'
OLYMP_JUDGE_IP=10.20.30.227

# Files from git get the addresses filled in; a file that names an unknown one is not installed.
printf 'ExecStart=dmoj -p 9999 @OLYMP_WEB_IP@\nallow @OLYMP_JUDGE_IP@ from @OLYMP_PROXY_IP@\n' > "$T/unit"
check "render fills the addresses in" \
    '[ "$(render "$T/unit")" = "$(printf "ExecStart=dmoj -p 9999 10.20.30.226\nallow 10.20.30.227 from 10.20.30.178")" ]'
check "needs_render sees the names" 'needs_render "$T/unit" && ! needs_render "$T/root/etc/fail2ban/jail.d/olymp.local"'
check "render fails when an address is unknown" '! (OLYMP_PROXY_IP= render "$T/unit" > /dev/null)'
check "render fails on a value that is not an address" '! (OLYMP_WEB_IP="1.2.3.4; rm" render "$T/unit" > /dev/null)'

# The names of the site's developers: taken once from the code deployed before, never kept in git.
G="$T/repo.git"
git init -q --bare "$G"
W="$T/work" && mkdir -p "$W/dmoj" "$W/judge/utils"
printf "X = 1\nOLYMP_DEVELOPERS = ('owner1', 'owner2')\n" > "$W/dmoj/settings.py"
printf "DEFAULT_SITE_OWNERS = ('owner1',)\n" > "$W/judge/utils/ai_pool.py"
git --git-dir="$G" --work-tree="$W" add -A &&
    git -c user.name=t -c user.email=t@t --git-dir="$G" --work-tree="$W" commit -qm old
OLD=$(git --git-dir="$G" rev-parse HEAD)
PY='' bootstrap_names "$G" "$OLD"
check "the developers are taken from the code deployed before" 'grep -qx "OLYMP_DEVELOPERS=owner1 owner2" "$NETWORK_FILE"'
check "the site's owners too" 'grep -qx "OLYMP_SITE_OWNERS=owner1" "$NETWORK_FILE"'
check "the addresses stay" 'grep -qx OLYMP_PROXY_IP=10.20.30.178 "$NETWORK_FILE"'
check "the file stays the owner's alone" '[ "$(stat -c %a "$NETWORK_FILE")" = 600 ]'
PY='' bootstrap_names "$G" ""
check "the names are written once" '[ "$(grep -c "^OLYMP_DEVELOPERS=" "$NETWORK_FILE")" = 1 ]'
unset OLYMP_DEVELOPERS OLYMP_SITE_OWNERS
load_network
check "the names are loaded with their spaces" '[ "$OLYMP_DEVELOPERS|$OLYMP_SITE_OWNERS" = "owner1 owner2|owner1" ]'
check "a value that is not a list of names is refused" '! add_setting OLYMP_X "a;rm -rf"'
check "Django reads them" '[ "$(cd "$ROOT" && OLYMP_NETWORK_FILE="$NETWORK_FILE" python3 -c "
import importlib.util, sys
spec = importlib.util.spec_from_file_location(\"s\", \"dmoj/settings.py\")
src = open(\"dmoj/settings.py\").read()
start = src.index(\"def _read_network\")
ns = {\"os\": __import__(\"os\"), \"OLYMP_NETWORK_FILE\": \"$NETWORK_FILE\"}
exec(src[start:src.index(\"OLYMP_NETWORK = \")], ns)
v = ns[\"_read_network\"](\"$NETWORK_FILE\")
print(tuple(v[\"OLYMP_DEVELOPERS\"].split()))")" = "('"'"'owner1'"'"', '"'"'owner2'"'"')" ]'
check "no developer account is named in git" \
    '! git -C "$ROOT" grep -qE "OLYMP_DEVELOPERS = \(.[a-z]" -- dmoj judge ":!dmoj/ci_settings.py" ":!judge/test*"'

# Every file of git that names a machine's address names it through network.sh, and renders.
check "no address of the university network in git" \
    '! git -C "$ROOT" grep -qE "10\.10\.8\.[0-9]" -- . ":!scripts/dev/test_network.sh"'
while IFS= read -r f; do
    check "$f renders" 'render "$ROOT/$f" > /dev/null'
done < <(git -C "$ROOT" grep -lE '@OLYMP_(WEB|JUDGE|PROXY)_IP@' -- server-config scripts/systemd)

# The projects machine: the site's address is in the running agent's environment.
mkdir -p "$T/bin"
cat > "$T/bin/docker" <<'EOF'
#!/bin/bash
case "$1" in
    ps) echo abc123 ;;
    inspect) printf 'PATH=/usr/bin\nOLYMP_SITE_URLS=http://10.20.30.226 https://olymp.oshsu.kg\n' ;;
esac
EOF
chmod +x "$T/bin/docker"
NETWORK_FILE="$T/projects/network.env"
PATH="$T/bin:$PATH" bootstrap_network_projects
check "the projects machine keeps the site's address" '[ "$(cat "$NETWORK_FILE")" = OLYMP_WEB_IP=10.20.30.226 ]'
NETWORK_FILE="$T/none/network.env"
printf '#!/bin/bash\nexit 0\n' > "$T/bin/docker"
PATH="$T/bin:$PATH" bootstrap_network_projects
check "nothing is written when nothing is known" '[ ! -e "$NETWORK_FILE" ]'

[ "$failed" = 0 ] && echo "network: all tests passed"
exit $failed
