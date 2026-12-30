#!/bin/bash
# Tailscale on the olymp machines (olymp, judge, projects): SSH from anywhere, with no port opened in the
# university network. tailscaled only makes outgoing connections (UDP when the network lets it, otherwise
# its relays over TCP 443). The ordinary sshd answers on the tailnet address too, with the same keys:
# no Tailscale SSH, no password login, nothing else changes in sshd.
#
#   sudo bash tailscale.sh check                     what the network lets through; changes nothing
#   sudo bash tailscale.sh install olymp             install, join the tailnet as "olymp", start at boot
#   sudo bash tailscale.sh status                    address, connection, relays
#   sudo bash tailscale.sh remove                    leave the tailnet and remove the package
#
# Options (before or after the command):
#   --proxy http://host:port   the machine reaches the internet only through this HTTP proxy
#   --tag tag:oshsu            the tag of the auth key (default tag:oshsu)
#
# The auth key is never kept anywhere: it is asked with hidden input (run over `ssh -t`), or read from the
# TS_AUTHKEY variable. It goes to tailscale through a temporary file readable by root only, removed at once.
# Tagged machines have no key expiry, so they stay in the tailnet after reboots and without renewals.
set -uo pipefail

ETC=${OLYMP_TS_ETC:-/etc}
KEYRINGS=${OLYMP_TS_KEYRINGS:-/usr/share/keyrings}
PKGS=${OLYMP_TS_PKGS:-https://pkgs.tailscale.com/stable}
CONTROL=${OLYMP_TS_CONTROL:-https://controlplane.tailscale.com}
DERP=${OLYMP_TS_DERP:-https://derp1.tailscale.com}
TAG=tag:oshsu
PROXY=""
NAMES="olymp judge projects"

log() { echo "tailscale: $*"; }
die() { echo "tailscale: $*" >&2; exit 1; }

usage() {
    sed -n '2,19p' "$0" | sed 's/^# \{0,1\}//'
    exit "${1:-0}"
}

cmd="" name=""
while [ $# -gt 0 ]; do
    case "$1" in
        --proxy) PROXY=${2:-}; [ -n "$PROXY" ] || die "--proxy needs http://host:port"; shift 2 ;;
        --proxy=*) PROXY=${1#*=}; shift ;;
        --tag) TAG=${2:-}; shift 2 ;;
        --tag=*) TAG=${1#*=}; shift ;;
        -h|--help|help) usage 0 ;;
        check|install|status|remove)
            [ -z "$cmd" ] || die "one command at a time"
            cmd=$1; shift ;;
        *)
            if [ "$cmd" != install ] || [ -n "$name" ]; then die "unknown argument: $1"; fi
            name=$1; shift ;;
    esac
done
[ -n "$cmd" ] || usage 1
case "$TAG" in tag:[a-z0-9]*) ;; *) die "a tag looks like tag:oshsu" ;; esac
case "$PROXY" in ""|http://*|https://*) ;; *) die "the proxy looks like http://host:port" ;; esac

if [ "$(id -u)" != 0 ] && [ -z "${OLYMP_TS_TEST:-}" ]; then
    die "run it with sudo (admin on projects has no sudo: an account with sudo has to run it there)"
fi

# curl through the proxy, when there is one.
fetch() {
    if [ -n "$PROXY" ]; then
        curl -fsSL -m 20 --proxy "$PROXY" "$@"
    else
        curl -fsSL -m 20 "$@"
    fi
}

# An answer of any HTTP status means the host is reachable; only no connection at all is a failure.
reachable() {
    local code
    if [ -n "$PROXY" ]; then
        code=$(curl -sS -m 15 -o /dev/null -w '%{http_code}' --proxy "$PROXY" "$1" 2>/dev/null)
    else
        code=$(curl -sS -m 15 -o /dev/null -w '%{http_code}' "$1" 2>/dev/null)
    fi
    [ -n "$code" ] && [ "$code" != 000 ]
}

check_network() {
    local ok=0 env_proxy=${https_proxy:-${HTTPS_PROXY:-}}
    if [ -z "$PROXY" ] && [ -n "$env_proxy" ]; then
        log "this shell has a proxy in its environment ($env_proxy); add --proxy $env_proxy if that is the only way out"
    fi
    for url in "$PKGS/" "$CONTROL/key?v=71" "$DERP/"; do
        if reachable "$url"; then
            log "reachable: ${url%%\?*}"
        else
            log "NOT reachable: ${url%%\?*}"
            ok=1
        fi
    done
    if [ "$ok" = 0 ]; then
        log "outgoing HTTPS to Tailscale works${PROXY:+ through $PROXY}"
    else
        log "Tailscale cannot be reached from here${PROXY:+ through $PROXY}:"
        log "ask IT to allow outgoing TCP 443 to *.tailscale.com (and UDP 41641, 3478 if they can), or give the proxy"
    fi
    return "$ok"
}

write_proxy() {
    local f="$ETC/default/tailscaled"
    mkdir -p "$ETC/default"
    # tailscaled does not start without PORT; an empty file left here before the package would be kept by dpkg.
    grep -qs '^PORT=' "$f" || printf 'PORT="41641"\nFLAGS=""\n' >> "$f"
    sed -i '/^HTTPS\{0,1\}_PROXY=/d' "$f"
    if [ -n "$PROXY" ]; then
        printf 'HTTPS_PROXY=%s\nHTTP_PROXY=%s\n' "$PROXY" "$PROXY" >> "$f"
        log "tailscaled goes out through $PROXY ($f)"
    fi
}

install_package() {
    if command -v tailscale > /dev/null 2>&1; then
        log "the package is already installed: $(tailscale version 2>/dev/null | head -n 1)"
        return 0
    fi
    [ -r "$ETC/os-release" ] || die "$ETC/os-release is missing"
    local id codename
    # shellcheck disable=SC1091
    id=$(. "$ETC/os-release"; echo "${ID:-}")
    # shellcheck disable=SC1091
    codename=$(. "$ETC/os-release"; echo "${VERSION_CODENAME:-}")
    case "$id" in ubuntu|debian) ;; *) die "only Ubuntu and Debian are handled here (this is ${id:-unknown})" ;; esac
    [ -n "$codename" ] || die "no VERSION_CODENAME in $ETC/os-release"
    mkdir -p "$KEYRINGS" "$ETC/apt/sources.list.d"
    fetch "$PKGS/$id/$codename.noarmor.gpg" -o "$KEYRINGS/tailscale-archive-keyring.gpg" \
        || die "could not download the signing key of the Tailscale packages"
    fetch "$PKGS/$id/$codename.tailscale-keyring.list" -o "$ETC/apt/sources.list.d/tailscale.list" \
        || die "could not download the list of the Tailscale packages"
    local apt_proxy=()
    [ -n "$PROXY" ] && apt_proxy=(-o "Acquire::https::Proxy=$PROXY" -o "Acquire::http::Proxy=$PROXY")
    apt-get "${apt_proxy[@]}" update -q -o Dir::Etc::sourcelist="sources.list.d/tailscale.list" \
        -o Dir::Etc::sourceparts=- -o APT::Get::List-Cleanup=0 > /dev/null \
        || die "apt could not read the Tailscale packages"
    DEBIAN_FRONTEND=noninteractive apt-get "${apt_proxy[@]}" install -y -q tailscale > /dev/null \
        || die "the package did not install"
    apt-get clean
    log "installed $(tailscale version 2>/dev/null | head -n 1)"
}

read_key() {
    if [ -n "${TS_AUTHKEY:-}" ]; then
        printf '%s' "$TS_AUTHKEY"
        return 0
    fi
    { true < /dev/tty; } 2> /dev/null || die "no terminal to ask the auth key: connect with ssh -t, or set TS_AUTHKEY"
    local key
    printf 'Auth key (tskey-auth-..., not shown): ' > /dev/tty
    IFS= read -rs key < /dev/tty
    printf '\n' > /dev/tty
    printf '%s' "$key"
}

join_tailnet() {
    local key keyfile rc
    if tailscale status > /dev/null 2>&1; then
        log "already in the tailnet as $(tailscale status --self --peers=false 2>/dev/null | awk 'NR==1 {print $2}')"
        tailscale set --hostname="$name" --ssh=false --accept-dns=false --accept-routes=false > /dev/null 2>&1 || true
        return 0
    fi
    key=$(read_key)
    case "$key" in tskey-*) ;; *) die "that is not an auth key (it starts with tskey-)" ;; esac
    keyfile=$(mktemp)
    chmod 600 "$keyfile"
    printf '%s' "$key" > "$keyfile"
    key=""
    tailscale up --auth-key="file:$keyfile" --hostname="$name" --advertise-tags="$TAG" \
        --ssh=false --accept-dns=false --accept-routes=false --timeout=120s
    rc=$?
    rm -f "$keyfile"
    [ "$rc" = 0 ] || die "could not join the tailnet (a wrong or expired key, or the tag is not in the policy)"
    log "joined the tailnet as $name"
}

# ufw lets tailnet SSH in explicitly (tailscaled accepts tailscale0 itself, this is for older rule sets).
open_ssh_on_tailnet() {
    if command -v ufw > /dev/null 2>&1 && ufw status 2>/dev/null | grep -q '^Status: active'; then
        ufw allow in on tailscale0 to any port 22 proto tcp comment tailscale-ssh > /dev/null \
            && log "ufw: SSH allowed on tailscale0"
    fi
}

warn_sshd() {
    command -v sshd > /dev/null 2>&1 || return 0
    local pw
    pw=$(sshd -T 2>/dev/null | awk '$1 == "passwordauthentication" {print $2}')
    if [ "$pw" = yes ]; then
        log "WARNING: sshd still takes passwords; keys only would be safer (not changed here)"
    else
        log "sshd: keys only"
    fi
}

show_status() {
    command -v tailscale > /dev/null 2>&1 || die "Tailscale is not installed"
    log "address: $(tailscale ip -4 2>/dev/null | head -n 1)"
    tailscale status 2>/dev/null | sed 's/^/    /'
    tailscale netcheck 2>/dev/null | grep -E 'UDP|Nearest DERP|IPv4' | sed 's/^/    /'
}

case "$cmd" in
    check)
        check_network
        exit $?
        ;;
    install)
        [ -n "$name" ] || die "give the machine's name: $NAMES"
        case " $NAMES " in *" $name "*) ;; *) die "the name is one of: $NAMES" ;; esac
        check_network || exit 1
        install_package
        write_proxy
        systemctl reset-failed tailscaled > /dev/null 2>&1 || true
        systemctl enable --now tailscaled > /dev/null 2>&1 || die "tailscaled did not start"
        [ -n "$PROXY" ] && systemctl restart tailscaled
        join_tailnet
        open_ssh_on_tailnet
        warn_sshd
        show_status
        log "from the laptop: ssh $name-ts"
        ;;
    status)
        show_status
        ;;
    remove)
        if command -v tailscale > /dev/null 2>&1; then
            tailscale logout > /dev/null 2>&1 || true
            DEBIAN_FRONTEND=noninteractive apt-get purge -y -q tailscale > /dev/null || die "could not remove the package"
        fi
        rm -f "$ETC/apt/sources.list.d/tailscale.list" "$KEYRINGS/tailscale-archive-keyring.gpg"
        if command -v ufw > /dev/null 2>&1; then
            ufw delete allow in on tailscale0 to any port 22 proto tcp > /dev/null 2>&1 || true
        fi
        apt-get clean
        log "removed"
        ;;
esac
