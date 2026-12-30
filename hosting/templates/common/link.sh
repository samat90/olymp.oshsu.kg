#!/bin/sh
# What the app writes lives in the volume (/data), so it outlasts restarts and new builds:
#  - SQLite files (sqlite.list, paths from the app's folder) under /data/sqlite; a committed file is copied the first
#    time;
#  - whole folders (dirs.list, such as data/ and uploads/ of a PHP app) under /data/dirs; committed files are copied
#    the first time, later builds do not overwrite what the app wrote.
# The owner (the web server's user) gets these and /data itself. Usage: link.sh [base] [owner]
base=${1:-/app}
owner=${2:-}
list=/olymphost/sqlite.list
dirs=/olymphost/dirs.list

safe() {
    case "$1" in ''|/*|*..*) return 1 ;; esac
    return 0
}

if [ -s "$list" ]; then
    while IFS= read -r rel; do
        safe "$rel" || continue
        src="$base/$rel"
        dst="/data/sqlite/$rel"
        [ -L "$src" ] && continue
        mkdir -p "$(dirname "$dst")" "$(dirname "$src")" || continue
        if [ ! -e "$dst" ] && [ -f "$src" ]; then cp -p "$src" "$dst" || continue; fi
        rm -f "$src" && ln -s "$dst" "$src"
    done < "$list"
fi

if [ -s "$dirs" ]; then
    while IFS= read -r rel; do
        safe "$rel" || continue
        src="$base/$rel"
        dst="/data/dirs/$rel"
        [ -L "$src" ] && continue
        [ -e "$src" ] && [ ! -d "$src" ] && continue
        if [ ! -d "$dst" ]; then
            mkdir -p "$dst" || continue
            if [ -d "$src" ]; then cp -a "$src/." "$dst/" || continue; fi
        fi
        mkdir -p "$(dirname "$src")" || continue
        rm -rf "$src" && ln -s "$dst" "$src"
    done < "$dirs"
fi

if [ -n "$owner" ]; then
    chown "$owner" /data 2> /dev/null
    for d in /data/sqlite /data/dirs; do
        [ -d "$d" ] && chown -R "$owner" "$d"
    done
fi
exit 0
