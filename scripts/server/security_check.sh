#!/bin/bash
# Deeper security check of one machine than audit.sh. Read only: changes nothing, prints no passwords or keys.
#   olymp.oshsu.kg:  sudo bash scripts/server/security_check.sh web   2>&1 | tee /tmp/security-web.txt
#   judge.oshsu.kg:  sudo bash /tmp/olymp/security_check.sh judge     2>&1 | tee /tmp/security-judge.txt
# Lines: OK, WARN (worth fixing), INFO (to look at). The output is safe to send.
ROLE=${1:-web}
APP=${OLYMP_APP:-/var/www/olymp.oshsu.kg}
warn=0
ok() { echo "OK    $*"; }
bad() { echo "WARN  $*"; warn=$((warn + 1)); }
info() { echo "INFO  $*"; }
section() { echo; echo "== $*"; }

[ "$(id -u)" = 0 ] || { echo "run with sudo"; exit 1; }
echo "== $ROLE: $(hostname), $(date '+%F %T %Z'), $(uptime -p)"

section "system and updates"
info "$(. /etc/os-release && echo "$PRETTY_NAME"), kernel $(uname -r)"
[ -f /var/run/reboot-required ] && bad "a reboot is needed: $(tr '\n' ' ' < /var/run/reboot-required.pkgs 2>/dev/null)" \
    || ok "no reboot needed"
upgradable=$(apt list --upgradable 2>/dev/null | grep -c upgradable)
security=$(apt list --upgradable 2>/dev/null | grep -c -- '-security')
info "packages with updates: $upgradable, of them security: $security"
[ "$security" -gt 0 ] && apt list --upgradable 2>/dev/null | grep -- '-security' | cut -d/ -f1 | head -15 | sed 's/^/      /'
systemctl is-active --quiet unattended-upgrades && ok "automatic security updates are on" \
    || bad "automatic security updates are off"
info "last package install: $(grep -h ' install \| upgrade ' /var/log/dpkg.log 2>/dev/null | tail -1 | cut -c1-19)"
if command -v pro >/dev/null; then info "Ubuntu Pro / ESM: $(pro status 2>/dev/null | grep -E '^esm-' | tr -s ' ' | tr '\n' ';')"; fi

section "open ports (listening beyond this machine)"
ss -Htulpn 2>/dev/null | awk '$5 !~ /^(127\.|\[::1\]|::1)/ {print "      " $1, $5, $7}' | sed 's/users:((//; s/,fd=[0-9]*//g'

section "firewall"
if command -v ufw >/dev/null && ufw status 2>/dev/null | grep -q 'Status: active'; then ok "ufw is on"; ufw status | sed 's/^/      /'
else info "ufw is off"; fi
policy=$(iptables -S INPUT 2>/dev/null | head -1)
info "iptables INPUT: $policy, rules: $(iptables -S INPUT 2>/dev/null | grep -c '^-A')"
iptables -S INPUT 2>/dev/null | grep '^-A' | sed 's/^/      /'
info "ip6tables INPUT: $(ip6tables -S INPUT 2>/dev/null | head -1), rules: $(ip6tables -S INPUT 2>/dev/null | grep -c '^-A')"
if command -v nft >/dev/null; then info "nftables tables: $(nft list tables 2>/dev/null | tr '\n' ' ')"; fi
case "$policy" in *DROP*|*REJECT*) ok "incoming connections are closed by default" ;;
    *) info "incoming connections are open by default (policy ACCEPT); see the ports above" ;; esac

section "SSH"
sshd -T 2>/dev/null | grep -E '^(port|permitrootlogin|passwordauthentication|kbdinteractiveauthentication|pubkeyauthentication|permitemptypasswords|maxauthtries|x11forwarding|allowusers|allowgroups|listenaddress) ' \
    | sed 's/^/      /'
sshd -T 2>/dev/null | grep -q '^permitrootlogin yes' && bad "root may log in with a password"
sshd -T 2>/dev/null | grep -q '^permitemptypasswords yes' && bad "empty passwords are allowed"
sshd -T 2>/dev/null | grep -q '^passwordauthentication yes' && info "SSH accepts passwords (keys only is safer)"
for home in /root /home/*; do
    keys="$home/.ssh/authorized_keys"
    [ -f "$keys" ] && info "$keys: $(grep -cE '^(ssh|ecdsa|sk-)' "$keys") key(s), types: $(awk '/^(ssh|ecdsa|sk-)/ {print $1}' "$keys" | sort | uniq -c | tr -s ' ' | tr '\n' ',')"
done
failed=$(journalctl -u ssh -u sshd --since '-7 days' --no-pager 2>/dev/null | grep -cE 'Failed password|Invalid user')
info "failed SSH logins in 7 days: $failed"
journalctl -u ssh -u sshd --since '-7 days' --no-pager 2>/dev/null | grep -E 'Failed password|Invalid user' \
    | grep -oE 'from [0-9a-f.:]+' | sort | uniq -c | sort -rn | head -5 | sed 's/^/      /'
info "last logins:"
last -n 8 -F 2>/dev/null | grep -v '^$' | sed 's/^/      /'

section "fail2ban"
if systemctl is-active --quiet fail2ban; then ok "fail2ban is running"; fail2ban-client status 2>/dev/null | sed 's/^/      /'
else info "fail2ban is not running (SSH is reachable only inside the university network, so lower priority)"; fi

section "users and sudo"
awk -F: '$3 == 0 && $1 != "root" {print}' /etc/passwd | grep -q . && bad "other users with uid 0: $(awk -F: '$3 == 0 && $1 != "root" {print $1}' /etc/passwd)" \
    || ok "only root has uid 0"
empty=$(awk -F: '$2 == "" {print $1}' /etc/shadow)
[ -n "$empty" ] && bad "users without a password: $empty" || ok "no users with an empty password"
info "users with a login shell: $(awk -F: '$7 !~ /(nologin|false|sync|halt|shutdown)$/ {print $1}' /etc/passwd | tr '\n' ' ')"
info "sudo without a password:"
grep -rhE 'NOPASSWD' /etc/sudoers /etc/sudoers.d 2>/dev/null | grep -v '^#' | sed 's/^/      /'
grep -rhE 'NOPASSWD: *ALL *$' /etc/sudoers /etc/sudoers.d 2>/dev/null | grep -v '^#' | grep -q . \
    && info "some account has sudo for everything without a password: anyone who gets into it is root"

section "services and who runs them"
ps -eo user:12,pid,comm --sort=user 2>/dev/null | awk 'NR > 1 && $1 == "root"' | awk '{print $3}' | sort -u \
    | grep -vE '^(systemd.*|kworker.*|kthreadd|ksoftirqd.*|migration.*|rcu_.*|cpuhp.*|idle_inject.*|irq.*|watchdog.*|sshd|cron|agetty|init|bash|sh|awk|grep|head|ps|sed|sort|tr|sudo|tee|timeout|.*/.*)$' \
    | tr '\n' ' ' | sed 's/^/INFO  processes running as root: /'; echo
for unit in $(systemctl list-units --type=service --state=running --no-legend 2>/dev/null | awk '{print $1}' | grep '^olymp-'); do
    user=$(systemctl show -p User --value "$unit"); info "$unit runs as ${user:-root}"
done
if command -v docker >/dev/null && systemctl is-active --quiet docker; then
    info "docker containers:"; docker ps --format '      {{.Names}} {{.Ports}}' 2>/dev/null
fi

section "secret files"
check_file() {
    [ -e "$1" ] || return
    perm=$(stat -c '%a %U:%G' "$1")
    case "${perm%% *}" in
        600|640|400|440|700|750) ok "$1 $perm" ;;
        *) bad "$1 $perm: readable by everyone, chmod 600" ;;
    esac
}
for f in "$APP/dmoj/local_settings.py" "$APP/dmoj/site_secrets.json" /home/admin/runner.secret \
         /home/admin/judge-config/judge.yml /home/admin/olymp-runner/runner.secret /etc/olymp-runner/runner.secret \
         /etc/letsencrypt/live/*/privkey.pem /home/*/.ssh/id_* /root/.ssh/id_* /home/admin/.pgpass; do
    case "$f" in *.pub) continue ;; esac
    check_file "$f"
done
ww=$(find "$APP" /home /etc /var/www -xdev -type f -perm -0002 2>/dev/null | grep -v '/proc/' | head -20)
[ -n "$ww" ] && { bad "files anyone may change:"; echo "$ww" | sed 's/^/      /'; } || ok "no files writable by everyone in the app, /home, /etc"
info "files with the setuid bit outside the usual: $(find / -xdev -perm -4000 -type f 2>/dev/null | grep -vE '^/(usr/bin/(sudo|su|passwd|chsh|chfn|gpasswd|newgrp|mount|umount|fusermount3?|pkexec)|usr/lib/(openssh|dbus|policykit|polkit|snapd|eject|x86_64-linux-gnu))' | tr '\n' ' ')"

if [ "$ROLE" = web ]; then
    section "nginx and TLS"
    nginx -t 2>&1 | tail -1 | sed 's/^/      /'
    nginx -T 2>/dev/null | grep -E '^\s*(server_tokens|ssl_protocols|ssl_ciphers|add_header (Strict|X-Frame|X-Content|Referrer|Content-Security))' \
        | sort -u | sed 's/^ */      /'
    for cert in /etc/letsencrypt/live/*/fullchain.pem; do
        [ -f "$cert" ] || continue
        end=$(openssl x509 -enddate -noout -in "$cert" | cut -d= -f2)
        days=$(( ($(date -d "$end" +%s) - $(date +%s)) / 86400 ))
        [ "$days" -lt 20 ] && bad "$cert ends in $days days ($end)" || ok "$cert valid $days more days"
    done
    systemctl list-timers --all 2>/dev/null | grep -q certbot && ok "certbot renewal timer exists" || info "no certbot timer"
    info "headers of the site:"
    curl -sI -m 10 --noproxy '*' --resolve olymp.oshsu.kg:443:127.0.0.1 https://olymp.oshsu.kg/ 2>/dev/null \
        | grep -iE '^(HTTP|server|strict-transport|x-frame|x-content-type|referrer-policy|content-security)' | sed 's/^/      /'
    if echo | openssl s_client -connect 127.0.0.1:443 -servername olymp.oshsu.kg -tls1_2 >/dev/null 2>&1; then
        for proto in tls1 tls1_1; do
            echo | openssl s_client -connect 127.0.0.1:443 -servername olymp.oshsu.kg "-$proto" >/dev/null 2>&1 \
                && bad "old TLS ($proto) is accepted" || ok "old TLS ($proto) is refused"
        done
    else
        info "TLS on 127.0.0.1:443 does not answer, old TLS not checked"
    fi

    section "PostgreSQL and Redis"
    info "PostgreSQL listen_addresses: $(sudo -u postgres psql -Atc 'show listen_addresses' 2>/dev/null)"
    hba=$(sudo -u postgres psql -Atc 'show hba_file' 2>/dev/null)
    [ -n "$hba" ] && grep -vE '^\s*(#|$)' "$hba" | sed 's/^/      /'
    [ -n "$hba" ] && grep -vE '^\s*#' "$hba" | grep -E '\btrust\b' | grep -vE '\b(local)\b' | grep -q . \
        && bad "pg_hba.conf trusts network connections without a password"
    redis=$(ls /etc/redis/redis.conf 2>/dev/null)
    if [ -n "$redis" ]; then
        info "Redis bind: $(grep -E '^bind ' "$redis" | cut -d' ' -f2-), protected-mode: $(grep -E '^protected-mode' "$redis" | cut -d' ' -f2), password: $(grep -qE '^requirepass ' "$redis" && echo set || echo none)"
    fi

    section "Django"
    if [ -x "$APP/venv/bin/python" ]; then
        (cd "$APP" && sudo -u "$(stat -c %U "$APP")" venv/bin/python manage.py check --deploy 2>&1 | grep -E '^\?|WARNING|issues' | sed 's/^/      /')
    fi
    info "nginx 429 answers (limits) in the current log: $(awk '$9 == 429' /var/log/nginx/access.log 2>/dev/null | wc -l)"
else
    section "code runner"
    info "olymp-runner runs as: $(ps -o user= -p "$(systemctl show -p MainPID --value olymp-runner)" 2>/dev/null)"
    iptables -S INPUT 2>/dev/null | grep -E -- '--dport (9910|9999)' | sed 's/^/      /'
    iptables -S OUTPUT 2>/dev/null | grep -- 'owner' | sed 's/^/      /'
fi

echo
echo "== $warn warning(s)"
