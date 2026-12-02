#!/bin/sh
set -eu

SCRIPT_DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
PATCH="$SCRIPT_DIR/nokia6300-rockbox-upstream.patch"
TARGET="${1:-$SCRIPT_DIR/rockbox}"
BASE_REV="2cd9df1d7dfeceebd488f7f91acb926a086c06a3"

if [ ! -f "$PATCH" ]; then
    printf 'Missing patch file: %s\n' "$PATCH" >&2
    exit 1
fi

if [ ! -e "$TARGET" ]; then
    git clone https://github.com/Rockbox/rockbox.git "$TARGET"
    git -C "$TARGET" checkout "$BASE_REV"
fi

if git -C "$TARGET" apply --reverse --check "$PATCH" 2>/dev/null; then
    printf 'Patch already applied in %s\n' "$TARGET"
    exit 0
fi

git -C "$TARGET" apply --check "$PATCH"
git -C "$TARGET" apply "$PATCH"
printf 'Applied %s to %s\n' "$PATCH" "$TARGET"
