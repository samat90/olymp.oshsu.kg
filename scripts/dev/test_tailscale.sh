#!/bin/bash
# Tests of scripts/server/tailscale.sh. curl, apt-get, systemctl, tailscale, ufw and sshd are stand-ins that answer
# from files in a scratch folder and write what they were asked to $T/calls; /etc and the keyrings are scratch folders.
#
#   bash scripts/dev/test_tailscale.sh
set -uo pipefail

ROOT=$(cd "$(dirname "$0")/../.." && pwd)
SCRIPT="$ROOT/scripts/server/tailscale.sh"
T=$(mktemp -d)
trap 'rm -rf "$T"' EXIT
mkdir -p "$T/bin" "$T/stubs"

# curl: a host is down when $T/down-<host> exists; downloads write a small file.
cat > "$T/bin/curl" <<EOF
#!/bin/bash
out="" url="" w=""
while [ \$# -gt 0 ]; do
    case "\$1" in
        -o) out=\$2; shift 2 ;;
        -w) w=1; shift 2 ;;
        -m) shift 2 ;;
        --proxy) echo "curl proxy \$2" >> "$T/calls"; shift 2 ;;
        -*) shift ;;
        *) url=\$1; shift ;;
    esac
done
host=\${url#*://}; host=\${host%%/*}
echo "curl \$url" >> "$T/calls"
if [ -f "$T/down-\$host" ]; then exit 7; fi
[ -n "\$out" ] && [ "\$out" != /dev/null ] && echo "data from \$url" > "\$out"
[ -n "\$w" ] && printf '200'
exit 0
EOF
# tailscale: absent until apt-get installs it; "up" checks the key file and keeps the key it found.
cat > "$T/stubs/tailscale" <<EOF
#!/bin/bash
echo "tailscale \$*" >> "$T/calls"
case "\$1" in
    version) echo 1.90.0 ;;
    status) [ -f "$T/joined" ] || exit 1; echo "100.101.1.1 olymp tagged-devices linux -" ;;
    up)
        for a in "\$@"; do
            case "\$a" in
                --auth-key=file:*) f=\${a#--auth-key=file:}
                    [ "\$(stat -c %a "\$f")" = 600 ] || { echo "key file not 600" >&2; exit 9; }
                    cat "\$f" > "$T/key-seen"; echo "\$f" > "$T/key-path" ;;
            esac
        done
        [ -f "$T/up-fails" ] && exit 1
        touch "$T/joined" ;;
    ip) echo 100.101.1.1 ;;
    netcheck) printf '\t* UDP: false\n\t* Nearest DERP: Frankfurt\n' ;;
esac
exit 0
EOF
cat > "$T/bin/apt-get" <<EOF
#!/bin/bash
echo "apt-get \$*" >> "$T/calls"
case " \$* " in *" install "*) [ -e "$T/etc/default/tailscaled" ] && touch "$T/default-too-early"; cp "$T/stubs/tailscale" "$T/bin/tailscale"; chmod +x "$T/bin/tailscale" ;; esac
case " \$* " in *" purge "*) rm -f "$T/bin/tailscale" ;; esac
exit 0
EOF
cat > "$T/bin/systemctl" <<EOF
#!/bin/bash
echo "systemctl \$*" >> "$T/calls"
EOF
cat > "$T/bin/ufw" <<EOF
#!/bin/bash
echo "ufw \$*" >> "$T/calls"
[ "\$1" = status ] && { [ -f "$T/ufw-active" ] && echo "Status: active" || echo "Status: inactive"; }
exit 0
EOF
cat > "$T/bin/sshd" <<EOF
#!/bin/bash
[ -f "$T/sshd-passwords" ] && echo "passwordauthentication yes" || echo "passwordauthentication no"
EOF
chmod +x "$T/bin/"* "$T/stubs/"*

pass=0 fail=0
ok() { echo "  ok: $1"; pass=$((pass + 1)); }
bad() { echo "  FAIL: $1"; fail=$((fail + 1)); }
check() { if eval "$2"; then ok "$1"; else bad "$1"; echo "--- output"; cat "$T/out"; echo "--- calls"; cat "$T/calls" 2>/dev/null; fi; }

reset() {
    rm -rf "$T/etc" "$T/keyrings" "$T/calls" "$T"/down-* "$T/joined" "$T/key-seen" "$T/key-path" "$T/up-fails" "$T/default-too-early" \
        "$T/ufw-active" "$T/sshd-passwords" "$T/bin/tailscale"
    mkdir -p "$T/etc"
    printf 'ID=ubuntu\nVERSION_CODENAME=noble\n' > "$T/etc/os-release"
    touch "$T/calls"
}

run() {
    env -i PATH="$T/bin:/usr/bin:/bin" HOME="$T" OLYMP_TS_TEST=1 OLYMP_TS_ETC="$T/etc" \
        OLYMP_TS_KEYRINGS="$T/keyrings" ${KEY:+TS_AUTHKEY="$KEY"} setsid bash "$SCRIPT" "$@" > "$T/out" 2>&1 < /dev/null
}

echo "== check"
reset
run check; rc=$?
check "all reachable: exit 0" '[ $rc = 0 ] && grep -q "outgoing HTTPS to Tailscale works" "$T/out"'
check "check changes nothing" '! grep -qE "^(apt-get|systemctl|tailscale)" "$T/calls" && [ ! -e "$T/etc/default" ]'
reset
touch "$T/down-controlplane.tailscale.com"
run check; rc=$?
check "control plane down: exit 1 and says what to ask IT" '[ $rc = 1 ] && grep -q "NOT reachable: https://controlplane" "$T/out" && grep -q "ask IT" "$T/out"'

echo "== install"
reset
touch "$T/ufw-active"
KEY=tskey-auth-secret123 run install olymp; rc=$?
check "install succeeds" '[ $rc = 0 ]'
check "repository key and list written" '[ -s "$T/keyrings/tailscale-archive-keyring.gpg" ] && grep -q "stable/ubuntu/noble.tailscale-keyring.list" "$T/etc/apt/sources.list.d/tailscale.list"'
check "package installed and apt cache cleaned" 'grep -q "apt-get .*install -y -q tailscale" "$T/calls" && grep -q "^apt-get clean" "$T/calls"'
check "tailscaled enabled" 'grep -q "systemctl enable --now tailscaled" "$T/calls"'
check "joined with name, tag, no Tailscale SSH, no DNS" 'grep -q "tailscale up --auth-key=file:.* --hostname=olymp --advertise-tags=tag:oshsu --ssh=false --accept-dns=false --accept-routes=false" "$T/calls"'
check "the key reached tailscale" '[ "$(cat "$T/key-seen")" = tskey-auth-secret123 ]'
check "the key is not on any command line" '! grep -q secret123 "$T/calls"'
check "the key file is removed" '[ ! -e "$(cat "$T/key-path")" ]'
check "ufw lets SSH in on tailscale0" 'grep -q "ufw allow in on tailscale0 to any port 22 proto tcp" "$T/calls"'
check "no proxy file without --proxy" '! grep -q PROXY "$T/etc/default/tailscaled" 2>/dev/null'
check "tailscaled gets its PORT, its settings are not touched before the package" 'grep -q "^PORT=" "$T/etc/default/tailscaled" && [ ! -e "$T/default-too-early" ]'
check "shows the address" 'grep -q "address: 100.101.1.1" "$T/out"'

echo "== install again (already joined)"
: > "$T/calls"
KEY="" run install olymp; rc=$?
check "second run succeeds without a key" '[ $rc = 0 ]'
check "no reinstall, no new join" '! grep -q "install -y" "$T/calls" && ! grep -q "tailscale up" "$T/calls"'

echo "== install through a proxy"
reset
KEY=tskey-auth-x run install judge --proxy http://10.20.30.1:3128; rc=$?
check "install succeeds" '[ $rc = 0 ]'
check "curl and apt use the proxy" 'grep -q "curl proxy http://10.20.30.1:3128" "$T/calls" && grep -q "Acquire::https::Proxy=http://10.20.30.1:3128" "$T/calls"'
check "tailscaled gets the proxy" 'grep -qx "HTTPS_PROXY=http://10.20.30.1:3128" "$T/etc/default/tailscaled" && grep -q "systemctl restart tailscaled" "$T/calls"'
check "ufw untouched when inactive" '! grep -q "ufw allow" "$T/calls"'

echo "== refusals"
reset
KEY=tskey-auth-x run install web; rc=$?
check "unknown machine name refused" '[ $rc != 0 ] && grep -q "the name is one of" "$T/out" && ! grep -q "^apt-get" "$T/calls"'
reset
KEY=tskey-auth-x run install; rc=$?
check "missing name refused" '[ $rc != 0 ] && grep -q "give the machine" "$T/out"'
reset
KEY=password run install projects; rc=$?
check "a non-key refused, tailscale not asked to join" '[ $rc != 0 ] && grep -q "not an auth key" "$T/out" && ! grep -q "tailscale up" "$T/calls"'
reset
KEY="" run install projects; rc=$?
check "no key and no terminal: refused" '[ $rc != 0 ] && grep -q "no terminal" "$T/out" && ! grep -q "tailscale up" "$T/calls"'
reset
touch "$T/up-fails"
KEY=tskey-auth-x run install projects; rc=$?
check "failed join reported, key file removed" '[ $rc != 0 ] && grep -q "could not join" "$T/out" && [ ! -e "$(cat "$T/key-path")" ]'
reset
touch "$T/down-pkgs.tailscale.com"
KEY=tskey-auth-x run install olymp; rc=$?
check "no install when Tailscale is unreachable" '[ $rc != 0 ] && ! grep -q "^apt-get" "$T/calls"'
reset
KEY=tskey-auth-x run install olymp --proxy 10.0.0.1:3128; rc=$?
check "a proxy without http:// refused" '[ $rc != 0 ] && grep -q "the proxy looks like" "$T/out"'
reset
printf 'ID=fedora\nVERSION_CODENAME=x\n' > "$T/etc/os-release"
KEY=tskey-auth-x run install olymp; rc=$?
check "other systems refused" '[ $rc != 0 ] && grep -q "only Ubuntu and Debian" "$T/out"'

echo "== sshd warning"
reset
touch "$T/sshd-passwords"
KEY=tskey-auth-x run install olymp
check "password login is pointed out" 'grep -q "WARNING: sshd still takes passwords" "$T/out"'

echo "== remove"
reset
KEY=tskey-auth-x run install olymp
: > "$T/calls"
run remove; rc=$?
check "remove succeeds" '[ $rc = 0 ]'
check "logout, purge, files gone" 'grep -q "tailscale logout" "$T/calls" && grep -q "purge -y -q tailscale" "$T/calls" && [ ! -e "$T/etc/apt/sources.list.d/tailscale.list" ] && [ ! -e "$T/keyrings/tailscale-archive-keyring.gpg" ]'

echo "== syntax"
bash -n "$SCRIPT" && ok "bash -n" || bad "bash -n"
if command -v shellcheck > /dev/null; then
    shellcheck --shell=bash "$SCRIPT" && ok "shellcheck" || bad "shellcheck"
fi

echo "passed: $pass, failed: $fail"
[ "$fail" = 0 ]
