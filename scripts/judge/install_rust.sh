#!/bin/bash
# Installs the Rust compiler for submissions on the judge machine: rustc and the standard library of one
# fixed stable release from static.rust-lang.org, checked by SHA-256. No Cargo, no crates, no rustup.
# Runs as admin (no root needed): sync_judge.sh pipes it to the judge on every deploy, and it does
# nothing when the toolchain is already there. By hand on the judge:
#
#   bash install_rust.sh            # install if missing
#   bash install_rust.sh --check    # exit 0 when installed, 1 otherwise
#
# The executor scripts/judge/RUST.py looks for the compiler at $PREFIX/bin/rustc.
set -euo pipefail

VERSION=1.100.1
DATE=2026-11-27
TARGET=x86_64-unknown-linux-gnu
RUSTC_SHA256=e8e8f0a79da23a7526aea34f2da59e96ea8f51e4ef5e5a3831f71f41e63a495e
STD_SHA256=27c6ff8ce7d6a968dc98c74e0c214a92a1e7b61d7c2b027189040bc649a4bdc1
PREFIX=${OLYMP_RUST_PREFIX:-/home/admin/toolchains/rust-$VERSION}
DIST=${OLYMP_RUST_DIST:-https://static.rust-lang.org/dist/$DATE}
# After a failed download the next attempt waits RETRY_HOURS, so frequent deploy runs do not download every time.
FAILED=${OLYMP_RUST_FAILED:-$HOME/.olymp-rust-failed}
RETRY_HOURS=${OLYMP_RUST_RETRY_HOURS:-6}

installed() {
    [ -x "$PREFIX/bin/rustc" ] && "$PREFIX/bin/rustc" --version 2>/dev/null | grep -q "^rustc $VERSION "
}

if [ "${1:-}" = "--check" ]; then
    installed
    exit
fi
if installed; then
    exit 0
fi
if [ -f "$FAILED" ] && [ -n "$(find "$FAILED" -mmin -$((RETRY_HOURS * 60)) 2>/dev/null)" ]; then
    echo "the last attempt failed at $(date -r "$FAILED" '+%F %T'); the next one in $RETRY_HOURS hours after it"
    exit 1
fi

work=$(mktemp -d)
trap 'rm -rf "$work" "$PREFIX.new"' EXIT
trap 'touch "$FAILED"' ERR
for part in "rustc:$RUSTC_SHA256" "rust-std:$STD_SHA256"; do
    name=${part%%:*}
    sum=${part#*:}
    file="$name-$VERSION-$TARGET.tar.xz"
    curl -fsSL --retry 3 --connect-timeout 20 "$DIST/$file" -o "$work/$file"
    echo "$sum  $work/$file" | sha256sum -c --quiet -
    tar xJf "$work/$file" -C "$work"
done

# Both parts go into a fresh folder next to the final one, which then replaces it in one step.
rm -rf "$PREFIX.new"
mkdir -p "$PREFIX.new"
for name in rustc rust-std; do
    bash "$work/$name-$VERSION-$TARGET/install.sh" --prefix="$PREFIX.new" --disable-ldconfig \
        --without=rust-docs > /dev/null
done
rm -rf "$PREFIX.new/share/doc" "$PREFIX.new/lib/rustlib/uninstall.sh"
# Public software: every judge and the code runner read it.
chmod -R a+rX "$PREFIX.new"
"$PREFIX.new/bin/rustc" --version | grep -q "^rustc $VERSION "
rm -rf "$PREFIX"
mv "$PREFIX.new" "$PREFIX"
rm -f "$FAILED"
echo "rust $VERSION installed in $PREFIX"
