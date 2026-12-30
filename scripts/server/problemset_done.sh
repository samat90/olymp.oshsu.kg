#!/bin/bash
# problemset_done.sh <set folder> <marker file>: exits 0 when every problem of the set was added already.
#
# The marker holds a fingerprint of the set's folder list. A set that gets a new problem folder later (a problem
# of an olympiad replaced, for one) is looked at again; the import only adds what is missing by name.
# A marker written before fingerprints existed is empty: it is taken as it is for the old archive sets (a problem
# renamed on the site would come back as a copy), while the monthly sets, all present by name, are looked at again.
set -u
src=$1
marker=$2
sig=$( (cd "$src" 2>/dev/null && LC_ALL=C ls -1 | grep -vx build) | sha1sum | cut -c1-16)
[ -f "$marker" ] || exit 1
have=$(cat "$marker")
if [ -z "$have" ]; then
    case "$(basename "$src")" in
        monthly*) exit 1 ;;
        *) echo "$sig" > "$marker"; exit 0 ;;
    esac
fi
[ "$have" = "$sig" ]
