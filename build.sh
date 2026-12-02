#!/bin/sh
set -eu

SCRIPT_DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
OVERLAY=""

while [ $# -gt 0 ]; do
    case "$1" in
        --overlay)
            OVERLAY="${2:-}"
            shift 2
            ;;
        *)
            printf 'Usage: %s [--overlay <dir>]\n' "$0" >&2
            exit 1
            ;;
    esac
done

TMP_LINK=""
cleanup() {
    if [ -n "$TMP_LINK" ] && [ -L "$TMP_LINK" ]; then
        rm -f "$TMP_LINK"
    fi
}
trap cleanup EXIT INT TERM

case "$SCRIPT_DIR" in
    *" "*|*"	"*)
        KEY=$(printf '%s' "$SCRIPT_DIR" | cksum | awk '{print $1}')
        CAND="${TMPDIR:-/tmp}/rb_ws_$KEY"
        if [ -e "$CAND" ] && [ ! -L "$CAND" ]; then
            TMP_LINK=$(mktemp -u "${TMPDIR:-/tmp}/rb_ws.XXXXXX")
        else
            TMP_LINK="$CAND"
        fi
        ln -sfn "$SCRIPT_DIR" "$TMP_LINK"
        WS="$TMP_LINK"
        ;;
    *)
        WS="$SCRIPT_DIR"
        ;;
esac

SDK="${NOKIA6300_SDK_PATH:-$WS/tools/toolchain}"
SYSROOT="${NOKIA6300_SYSROOT_PATH:-$WS/tools/sysroot}"

if [ ! -x "$SDK/bin/arm-linux-musleabihf-gcc" ]; then
    printf 'Missing cross compiler at %s/bin/arm-linux-musleabihf-gcc\n' "$SDK" >&2
    exit 1
fi
if [ ! -f "$SYSROOT/usr/include/alsa/asoundlib.h" ]; then
    printf 'Missing ALSA sysroot headers at %s/usr/include/alsa/asoundlib.h\n' "$SYSROOT" >&2
    exit 1
fi

"$SCRIPT_DIR/apply_patch.sh" "$SCRIPT_DIR/rockbox"

BUILD_DIR="$WS/rockbox/build-nokia6300"
mkdir -p "$BUILD_DIR"

if [ ! -f "$BUILD_DIR/Makefile" ] || ! grep -Fq "$SDK" "$BUILD_DIR/Makefile" 2>/dev/null; then
    (cd "$BUILD_DIR" && NOKIA6300_SDK_PATH="$SDK" NOKIA6300_SYSROOT_PATH="$SYSROOT" ../tools/configure --target=nokia6300 --type=n)
fi

JOBS=$(nproc 2>/dev/null || echo 4)
(cd "$BUILD_DIR" && make -j"$JOBS" && make -j"$JOBS" fullzip)

if [ -n "$OVERLAY" ]; then
    python3 "$SCRIPT_DIR/tools/src/make_fat32.py" \
        --zip "$BUILD_DIR/rockbox-full.zip" \
        --binary "$BUILD_DIR/rockbox.nokia6300" \
        --overlay "$OVERLAY" \
        --out "$SCRIPT_DIR/rootfs/rockbox_cache.img"
else
    python3 "$SCRIPT_DIR/tools/src/make_fat32.py" \
        --zip "$BUILD_DIR/rockbox-full.zip" \
        --binary "$BUILD_DIR/rockbox.nokia6300" \
        --out "$SCRIPT_DIR/rootfs/rockbox_cache.img"
fi
