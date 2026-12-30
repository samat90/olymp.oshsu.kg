# shellcheck shell=bash
# Addresses of the machines inside the university network. They are never kept in git: each machine has them in
# $NETWORK_FILE (KEY=value lines, owned by admin):
#
#   OLYMP_WEB_IP     the web machine (the site, the judge bridge)
#   OLYMP_JUDGE_IP   the judge machine (judges, the code runner, backups)
#   OLYMP_PROXY_IP   the university's reverse proxy in front of the site
#
# and the names of the site's own accounts, which are not kept in git either (dmoj/settings.py reads them):
#
#   OLYMP_DEVELOPERS   the accounts with every right (judge/utils/roles.py), separated by spaces
#   OLYMP_SITE_OWNERS  whose learners the site's AI keys check without a limit (judge/utils/ai_pool.py)
#
# Sourced by the server scripts. Files kept in git name them as @OLYMP_WEB_IP@ and so on, and render() fills them
# in when they are installed. The first deploy that brings this file writes $NETWORK_FILE from the settings the
# machine already has (bootstrap_network), so nothing has to be done by hand.

NETWORK_FILE=${OLYMP_NETWORK_FILE:-/home/admin/.olymp/network.env}
NETWORK_KEYS="OLYMP_WEB_IP OLYMP_JUDGE_IP OLYMP_PROXY_IP"
NAME_KEYS="OLYMP_DEVELOPERS OLYMP_SITE_OWNERS"

load_network() {
    local key line value
    [ -r "$NETWORK_FILE" ] || return 0
    while IFS= read -r line || [ -n "$line" ]; do
        key=${line%%=*}
        value=${line#*=}
        case " $NETWORK_KEYS " in
            *" $key "*) value=${value//[\"\' ]/} ;;
            *)
                case " $NAME_KEYS " in *" $key "*) ;; *) continue ;; esac
                value=${value//[\"\']/}
                ;;
        esac
        # A value of the environment wins, for tests and one-off runs.
        [ -n "${!key:-}" ] || printf -v "$key" '%s' "$value"
        export "${key?}"
    done < "$NETWORK_FILE"
}

is_ipv4() {
    [[ $1 =~ ^[0-9]{1,3}(\.[0-9]{1,3}){3}$ ]]
}

# render FILE: the file with @OLYMP_...@ filled in; fails (prints nothing) when one of them is not known here.
render() {
    local key value text
    text=$(cat "$1") || return 1
    for key in $NETWORK_KEYS; do
        case "$text" in *"@$key@"*) ;; *) continue ;; esac
        value=${!key:-}
        is_ipv4 "$value" || return 1
        text=${text//@$key@/$value}
    done
    printf '%s\n' "$text"
}

needs_render() {
    grep -q '@OLYMP_[A-Z_]*@' "$1" 2> /dev/null
}

# save_network KEY=value...: writes the known values once; an existing file is never changed.
save_network() {
    local pair out=
    [ -e "$NETWORK_FILE" ] && return 0
    for pair in "$@"; do
        is_ipv4 "${pair#*=}" && out+="$pair"$'\n'
    done
    [ -n "$out" ] || return 1
    mkdir -p "$(dirname "$NETWORK_FILE")" && chmod 700 "$(dirname "$NETWORK_FILE")"
    (umask 077 && printf '%s' "$out" > "$NETWORK_FILE")
}

# add_setting KEY VALUE: adds a line for KEY when the file has none (names: letters, digits, _ . @ + -, spaces).
add_setting() {
    local key=$1 value=$2
    [[ $value =~ ^[A-Za-z0-9_.@+-]+(\ [A-Za-z0-9_.@+-]+)*$ ]] || return 1
    grep -q "^$key=" "$NETWORK_FILE" 2> /dev/null && return 0
    mkdir -p "$(dirname "$NETWORK_FILE")" && chmod 700 "$(dirname "$NETWORK_FILE")"
    (umask 077 && printf '%s=%s\n' "$key" "$value" >> "$NETWORK_FILE")
}

# The names of the site's accounts, once: from the code that was deployed before they left git ($1 the git dir,
# $2 that commit), or else from the database (the developer badge).
bootstrap_names() {
    local git_dir=$1 commit=$2 developers owners
    grep -q '^OLYMP_DEVELOPERS=' "$NETWORK_FILE" 2> /dev/null &&
        grep -q '^OLYMP_SITE_OWNERS=' "$NETWORK_FILE" 2> /dev/null && return 0
    if [ -n "$commit" ]; then
        developers=$(git --git-dir="$git_dir" show "$commit:dmoj/settings.py" 2> /dev/null |
            sed -n "s/^OLYMP_DEVELOPERS = (\(.*\))\$/\1/p" | tr -d "'," | head -n 1)
        owners=$(git --git-dir="$git_dir" show "$commit:judge/utils/ai_pool.py" 2> /dev/null |
            sed -n "s/^DEFAULT_SITE_OWNERS = (\(.*\))\$/\1/p" | tr -d "'," | head -n 1)
    fi
    if [ -z "$developers" ] && [ -n "${PY:-}" ]; then
        developers=$("$PY" manage.py shell -v 0 -c "from judge.models import Profile
print(' '.join(Profile.objects.filter(is_developer=True, user__is_superuser=True).order_by('id')
               .values_list('user__username', flat=True)))" 2> /dev/null | tail -n 1)
    fi
    [ -n "$owners" ] || owners=${developers%% *}
    [ -z "$developers" ] || add_setting OLYMP_DEVELOPERS "$developers"
    [ -z "$owners" ] || add_setting OLYMP_SITE_OWNERS "$owners"
}

first_ipv4() {
    grep -oE '[0-9]{1,3}(\.[0-9]{1,3}){3}' | grep -vE '^(127\.|0\.)' | head -n 1
}

# The web machine: the addresses are in its installed nginx and fail2ban settings.
bootstrap_network_web() {
    local root=${OLYMP_SYSTEM_ROOT:-} sudo=${SUDO-sudo -n} nginx jail proxy judge web
    [ -e "$NETWORK_FILE" ] && return 0
    nginx=$($sudo cat "$root/etc/nginx/sites-enabled/olymp.oshsu.kg" 2> /dev/null)
    jail=$($sudo cat "$root/etc/fail2ban/jail.d/olymp.local" 2> /dev/null)
    proxy=$(printf '%s\n' "$nginx" | grep -E '^\s*set_real_ip_from ' | first_ipv4)
    judge=$(printf '%s\n' "$nginx" | grep -oE 'http://[0-9.]+:9910' | first_ipv4)
    web=$(printf '%s\n' "$jail" | grep -E '^\s*ignoreip' | tr ' ' '\n' | first_ipv4)
    [ -n "$judge" ] && [ "$web" = "$judge" ] && web=
    [ -n "$web" ] || web=$(hostname -I 2> /dev/null | tr ' ' '\n' | first_ipv4)
    save_network "OLYMP_WEB_IP=$web" "OLYMP_JUDGE_IP=$judge" "OLYMP_PROXY_IP=$proxy"
}

# The projects machine: the site's address is in the environment of the running agent.
bootstrap_network_projects() {
    local urls web
    [ -e "$NETWORK_FILE" ] && return 0
    urls=$(docker ps -q --filter label=com.docker.compose.service=agent 2> /dev/null | head -n 1 |
        xargs -r docker inspect --format '{{range .Config.Env}}{{println .}}{{end}}' 2> /dev/null |
        grep '^OLYMP_SITE_URLS=')
    web=$(printf '%s\n' "${urls#*=}" | tr ' ' '\n' | grep -E '^http://[0-9.]+(:[0-9]+)?/?$' | first_ipv4)
    save_network "OLYMP_WEB_IP=$web"
}
