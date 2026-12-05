#!/bin/sh
set -eu

SCRIPT_DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
OVERLAY=""
SPLASH=""
NO_BOOTLOGO=0
WHITE_BOOTLOGO=0

usage() {
    printf 'Usage: %s [--overlay <dir>] [--splash <image>] [--no-bootlogo] [--white-bootlogo]\n' "$0" >&2
    exit 1
}

while [ $# -gt 0 ]; do
    case "$1" in
        --overlay)
            [ $# -ge 2 ] || usage
            OVERLAY="$2"
            shift 2
            ;;
        --splash)
            [ $# -ge 2 ] || usage
            SPLASH="$2"
            shift 2
            ;;
        --no-bootlogo)
            NO_BOOTLOGO=1
            shift
            ;;
        --white-bootlogo)
            WHITE_BOOTLOGO=1
            shift
            ;;
        *)
            usage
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

for tool in edlreboot fbgrab hwprobe sendkey usb_root_mode; do
    "$SDK/bin/arm-linux-musleabihf-gcc" -O2 -static -s \
        "$SCRIPT_DIR/tools/src/$tool.c" \
        -o "$SCRIPT_DIR/rootfs/stock_rb_ramdisk/sbin/$tool"
done

"$SCRIPT_DIR/apply_patch.sh" "$SCRIPT_DIR/rockbox"

BUILD_DIR="$WS/rockbox/build-nokia6300"
mkdir -p "$BUILD_DIR"

if [ ! -f "$BUILD_DIR/Makefile" ] || ! grep -Fq "$SDK" "$BUILD_DIR/Makefile" 2>/dev/null; then
    (cd "$BUILD_DIR" && NOKIA6300_SDK_PATH="$SDK" NOKIA6300_SYSROOT_PATH="$SYSROOT" ../tools/configure --target=nokia6300 --type=n)
fi

JOBS=$(nproc 2>/dev/null || echo 4)
rm -f "$BUILD_DIR/apps/main.o"
MAKE_DEFINES="-DAPPLICATION"
if [ "$NO_BOOTLOGO" -eq 1 ]; then
    MAKE_DEFINES="$MAKE_DEFINES -DNOKIA_NO_BOOTLOGO"
fi
if [ "$WHITE_BOOTLOGO" -eq 1 ]; then
    MAKE_DEFINES="$MAKE_DEFINES -DNOKIA_WHITE_BOOTLOGO"
fi
(cd "$BUILD_DIR" && make -j"$JOBS" EXTRA_DEFINES="$MAKE_DEFINES" && make -j"$JOBS" EXTRA_DEFINES="$MAKE_DEFINES" fullzip)

set -- \
    --zip "$BUILD_DIR/rockbox-full.zip" \
    --binary "$BUILD_DIR/rockbox.nokia6300" \
    --out "$SCRIPT_DIR/rootfs/rockbox_cache.img"
if [ -n "$OVERLAY" ]; then
    set -- "$@" --overlay "$OVERLAY"
fi
python3 "$SCRIPT_DIR/tools/src/make_fat32.py" "$@"

if [ -n "$SPLASH" ]; then
    python3 "$SCRIPT_DIR/tools/src/logo_gen.py" "$SPLASH" "$SCRIPT_DIR/rootfs/splash.img"
fi
