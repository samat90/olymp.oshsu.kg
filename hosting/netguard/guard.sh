#!/bin/sh
# The firewall of the projects' network. Traffic from the hosting network may go to the internet and to the VM's
# DNS resolvers, never to the university network, the tailnet, link-local addresses or the VM itself. Inside the
# network only Traefik and the agent open connections (to projects and services); a project reaches the shared
# databases on their ports and no other container: not another project, not the agent, not the builder.
# The rules are made again every minute (docker or a reboot may drop them) and checked every few seconds; every
# run fills a fresh chain and swaps it in, so nothing is ever doubled and there is no moment without rules.
#
# Env: SUBNET (the hosting network), TRAEFIK_IP AGENT_IP POSTGRES_IP MARIADB_IP (fixed addresses of the services;
# without TRAEFIK_IP the network stays open inside, as before), INTERVAL (seconds between full runs), CHECK (seconds
# between checks), RESOLV (resolv.conf files to read the resolvers from), ONCE=1 (apply and exit).
#   guard.sh remove: take the rules away.
SUBNET=${SUBNET:-172.30.0.0/16}
INTERVAL=${INTERVAL:-60}
CHECK=${CHECK:-5}
RESOLV=${RESOLV:-/host/resolve/resolv.conf /host/resolv.conf}
PRIVATE="10.0.0.0/8 172.16.0.0/12 192.168.0.0/16 100.64.0.0/10 169.254.0.0/16 127.0.0.0/8 0.0.0.0/8 224.0.0.0/4"

log() { echo "$(date '+%F %T') netguard: $*"; }

# Docker writes its rules with one of the two iptables back ends; ours go to the same one (DOCKER-USER exists there).
backend() {
    for b in iptables-nft iptables-legacy; do
        if $b -w -n -L DOCKER-USER > /dev/null 2>&1; then echo "$b"; return; fi
    done
    for b in iptables-nft iptables-legacy; do
        if $b -w -n -L DOCKER > /dev/null 2>&1 || $b -w -t nat -n -L DOCKER > /dev/null 2>&1; then
            echo "$b"; return
        fi
    done
    echo iptables
}

private() {  # private ADDRESS: true for an IPv4 address in one of the private ranges
    case "$1" in
        10.*|192.168.*|169.254.*|127.*) return 0 ;;
        172.*) second=$(echo "$1" | cut -d. -f2); [ "$second" -ge 16 ] && [ "$second" -le 31 ] ;;
        100.*) second=$(echo "$1" | cut -d. -f2); [ "$second" -ge 64 ] && [ "$second" -le 127 ] ;;
        *) return 1 ;;
    esac
}

# The VM's resolvers in private networks (public ones are reached anyway); docker's DNS asks them from inside the
# container's network, so they need their own way through. Loopback ones (systemd-resolved) are asked by docker
# from the host and need nothing.
resolvers() {
    for f in $RESOLV; do
        [ -f "$f" ] || continue
        sed -n 's/^[[:space:]]*nameserver[[:space:]]\{1,\}\([0-9.]\{7,15\}\)[[:space:]]*$/\1/p' "$f"
    done | sort -u | while read -r ip; do
        case "$ip" in 127.*) continue ;; esac
        private "$ip" && echo "$ip"
    done
}

fill_forward() {
    c=$1
    if [ -n "${TRAEFIK_IP:-}" ]; then
        $IPT -w -A "$c" -s "$SUBNET" -d "$SUBNET" -m conntrack --ctstate RELATED,ESTABLISHED -j ACCEPT
        for ip in $TRAEFIK_IP ${AGENT_IP:-}; do
            $IPT -w -A "$c" -s "$ip" -d "$SUBNET" -j ACCEPT
        done
        [ -n "${POSTGRES_IP:-}" ] && $IPT -w -A "$c" -s "$SUBNET" -d "$POSTGRES_IP" -p tcp --dport 5432 -j ACCEPT
        [ -n "${MARIADB_IP:-}" ] && $IPT -w -A "$c" -s "$SUBNET" -d "$MARIADB_IP" -p tcp --dport 3306 -j ACCEPT
        $IPT -w -A "$c" -s "$SUBNET" -d "$SUBNET" -j DROP
    else
        $IPT -w -A "$c" -s "$SUBNET" -d "$SUBNET" -j RETURN
    fi
    $IPT -w -A "$c" -s "$SUBNET" -m conntrack --ctstate RELATED,ESTABLISHED -j RETURN
    for ip in $DNS; do
        $IPT -w -A "$c" -s "$SUBNET" -d "$ip" -p udp --dport 53 -j RETURN
        $IPT -w -A "$c" -s "$SUBNET" -d "$ip" -p tcp --dport 53 -j RETURN
    done
    for net in $PRIVATE; do
        $IPT -w -A "$c" -s "$SUBNET" -d "$net" -j DROP
    done
    $IPT -w -A "$c" -j RETURN
}

fill_input() {
    $IPT -w -A "$1" -s "$SUBNET" -m conntrack --ctstate RELATED,ESTABLISHED -j RETURN
    $IPT -w -A "$1" -s "$SUBNET" -j DROP
    $IPT -w -A "$1" -j RETURN
}

# swap PARENT NAME FILL: fills NAME-A or NAME-B (the one not in use), puts the jump to it first in PARENT and only
# then removes the jump to the other one, so there is never a moment without the rules.
swap() {
    parent=$1 name=$2 fill=$3
    if $IPT -w -C "$parent" -j "$name-A" 2> /dev/null; then new="$name-B" old="$name-A"; else new="$name-A" old="$name-B"; fi
    while $IPT -w -C "$parent" -j "$new" 2> /dev/null; do $IPT -w -D "$parent" -j "$new"; done
    $IPT -w -N "$new" 2> /dev/null || $IPT -w -F "$new"
    $fill "$new" || return 1
    $IPT -w -I "$parent" 1 -j "$new" || return 1
    while $IPT -w -C "$parent" -j "$old" 2> /dev/null; do $IPT -w -D "$parent" -j "$old"; done
    $IPT -w -F "$old" 2> /dev/null
    return 0
}

# Our chain is the first rule of FORWARD itself, not of DOCKER-USER: Tailscale puts its own chain at the top of
# FORWARD, and it accepts everything going out to the tailnet before docker's chains are reached.
forward_parent() {
    echo FORWARD
}

# in_place: true while both jumps are the first rules of their chains (docker or someone else may have put rules
# before ours or flushed them).
in_place() {
    [ -n "${IPT:-}" ] || return 1
    first() { $IPT -w -S "$1" 2> /dev/null | sed -n '2p'; }
    case "$(first "$(forward_parent)")" in *"-j OLYMPHOST-FWD-"*) ;; *) return 1 ;; esac
    case "$(first INPUT)" in *"-j OLYMPHOST-IN-"*) ;; *) return 1 ;; esac
}

apply() {
    IPT=$(backend)
    DNS=$(resolvers | tr '\n' ' ')
    swap "$(forward_parent)" OLYMPHOST-FWD fill_forward || return 1
    # Jumps left in DOCKER-USER by an older version.
    for c in OLYMPHOST-FWD-A OLYMPHOST-FWD-B; do
        while $IPT -w -C DOCKER-USER -j "$c" 2> /dev/null; do $IPT -w -D DOCKER-USER -j "$c"; done
    done
    swap INPUT OLYMPHOST-IN fill_input
}

# Without br_netfilter the traffic between containers of one bridge never reaches iptables; docker loads it for a
# network with enable_icc false. Said once in the log, and the self-test reports it.
bridge_check() {
    f=/proc/sys/net/bridge/bridge-nf-call-iptables
    if [ "$(cat "$f" 2> /dev/null)" != 1 ]; then
        echo "bridge traffic does not pass iptables ($f is not 1)"
    fi
}

if [ "${1:-}" = remove ]; then
    # Takes our rules away (tests; the stack being removed for good).
    for b in iptables-nft iptables-legacy; do
        for pair in DOCKER-USER:OLYMPHOST-FWD FORWARD:OLYMPHOST-FWD INPUT:OLYMPHOST-IN; do
            parent=${pair%%:*} name=${pair#*:}
            for c in "$name-A" "$name-B"; do
                while $b -w -C "$parent" -j "$c" 2> /dev/null; do $b -w -D "$parent" -j "$c"; done
                $b -w -F "$c" 2> /dev/null && $b -w -X "$c" 2> /dev/null
            done
        done
    done
    exit 0
fi

state="" last=0 warned=""
while true; do
    now=$(date +%s)
    if [ "$state" != ok ] || [ $((now - last)) -ge "$INTERVAL" ] || ! in_place; then
        if apply 2> /tmp/guard.err; then
            [ "$state" = ok ] || log "rules applied with $IPT for $SUBNET${DNS:+, resolvers $DNS}"
            state=ok
        else
            [ "$state" = failed ] || log "rules not applied: $(tail -n 3 /tmp/guard.err)"
            state=failed
        fi
        last=$now
        problem=$(bridge_check)
        if [ -n "$problem" ] && [ "$warned" != "$problem" ]; then log "$problem"; fi
        warned=$problem
    fi
    [ "${ONCE:-}" = 1 ] && { [ "$state" = ok ]; exit $?; }
    sleep "$CHECK"
done
