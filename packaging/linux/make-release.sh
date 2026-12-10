#!/bin/sh
# Makes the source archive for a release, from the committed files at HEAD.
# Output: dist/Hass-Quickpanel-<version>.tar.gz and its SHA-256 sum.
#
# Commit (and tag) first: the archive contains only committed files.
# Run from anywhere: packaging/linux/make-release.sh

set -e

ROOT="$(cd "$(dirname "$0")/../.." && pwd)"

VERSION="$(sed -n 's/^__version__ = "\(.*\)"/\1/p' "$ROOT/src/version.py")"

[ -n "$VERSION" ] || { echo "error: no version in src/version.py" >&2; exit 1; }

if [ -n "$(git -C "$ROOT" status --porcelain --untracked-files=no)" ]; then
    echo "error: there are uncommitted changes; commit them first" >&2
    exit 1
fi

NAME="Hass-Quickpanel-$VERSION"
OUT="$ROOT/dist"

mkdir -p "$OUT"

git -C "$ROOT" archive --format=tar.gz --prefix="$NAME/" \
    -o "$OUT/$NAME.tar.gz" HEAD

# Stamp the archive's copy with its build identifier (see stamp_build.py).
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
tar -xzf "$OUT/$NAME.tar.gz" -C "$TMP"
python3 "$ROOT/packaging/stamp_build.py" "$TMP/$NAME" "$ROOT/build/build-counter.txt"
tar -czf "$OUT/$NAME.tar.gz" -C "$TMP" "$NAME"

(cd "$OUT" && sha256sum "$NAME.tar.gz" > "$NAME.tar.gz.sha256")

echo "Wrote $OUT/$NAME.tar.gz"
cat "$OUT/$NAME.tar.gz.sha256"
