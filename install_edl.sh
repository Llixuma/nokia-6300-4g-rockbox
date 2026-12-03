#!/bin/sh
set -eu

SCRIPT_DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
DEFAULT_LOADER="$SCRIPT_DIR/tools/loaders/8k.mbn"
BACKUP_DIR="$SCRIPT_DIR/backup"
UNPACK_KERNEL="$SCRIPT_DIR/stock_unpack/boot/kernel"
CACHE_IMG="$SCRIPT_DIR/rootfs/rockbox_cache.img"
BOOT_IMG="$SCRIPT_DIR/rootfs/rockbox_boot.img"
SYSTEM_IMG="$SCRIPT_DIR/rootfs/rockbox_system.img"
SPLASH_IMG="$SCRIPT_DIR/rootfs/splash.img"
SKIP_USERDATA=0
BOOT_ONLY=0
SPLASH_SRC=""

while [ $# -gt 0 ]; do
    case "$1" in
        --splash)
            SPLASH_SRC="${2:-}"
            shift 2
            ;;
        --skip-userdata-backup)
            SKIP_USERDATA=1
            shift
            ;;
        --boot-only)
            BOOT_ONLY=1
            shift
            ;;
        *)
            printf 'Usage: %s [--splash <image>] [--skip-userdata-backup] [--boot-only]\n' "$0" >&2
            exit 1
            ;;
    esac
done

ensure_edl() {
    if [ -n "${EDL_BIN:-}" ] || command -v edl >/dev/null 2>&1; then
        return 0
    fi
    if [ ! -f "$SCRIPT_DIR/tools/edl/edl.py" ]; then
        git clone --depth 1 --recurse-submodules https://github.com/bkerler/edl.git "$SCRIPT_DIR/tools/edl"
    fi
    if [ ! -x "$SCRIPT_DIR/tools/venv/bin/python" ]; then
        python3 -m venv "$SCRIPT_DIR/tools/venv"
        "$SCRIPT_DIR/tools/venv/bin/pip" install -r "$SCRIPT_DIR/tools/edl/requirements.txt"
    fi
}

run_edl() {
    LOADER_ARG=""
    if [ -n "${EDL_LOADER:-}" ]; then
        LOADER_ARG="$EDL_LOADER"
    elif [ -f "$DEFAULT_LOADER" ]; then
        LOADER_ARG="$DEFAULT_LOADER"
    fi
    if [ -n "${EDL_BIN:-}" ]; then
        if [ -n "$LOADER_ARG" ]; then
            "$EDL_BIN" --loader "$LOADER_ARG" "$@"
        else
            "$EDL_BIN" "$@"
        fi
    elif command -v edl >/dev/null 2>&1; then
        if [ -n "$LOADER_ARG" ]; then
            edl --loader "$LOADER_ARG" "$@"
        else
            edl "$@"
        fi
    else
        if [ -n "$LOADER_ARG" ]; then
            "$SCRIPT_DIR/tools/venv/bin/python" "$SCRIPT_DIR/tools/edl/edl.py" --loader "$LOADER_ARG" "$@"
        else
            "$SCRIPT_DIR/tools/venv/bin/python" "$SCRIPT_DIR/tools/edl/edl.py" "$@"
        fi
    fi
}

ensure_edl

mkdir -p "$BACKUP_DIR"

if [ "$BOOT_ONLY" -eq 1 ]; then
    if [ ! -f "$BACKUP_DIR/boot.bin" ]; then
        run_edl r boot "$BACKUP_DIR/boot.bin"
    fi
    if [ ! -f "$UNPACK_KERNEL" ]; then
        python3 "$SCRIPT_DIR/tools/src/unpack_bootimg.py" \
            --boot "$BACKUP_DIR/boot.bin" \
            --kernel "$UNPACK_KERNEL"
    fi
    python3 "$SCRIPT_DIR/tools/src/pack_bootimg.py" \
        --kernel "$UNPACK_KERNEL" \
        --rootfs "$SCRIPT_DIR/rootfs/stock_rb_ramdisk" \
        --out "$BOOT_IMG" \
        --out-cpio "$SCRIPT_DIR/rootfs/stock_rb_ramdisk.cpio.gz"
    run_edl w boot "$BOOT_IMG"
    run_edl reset
    exit 0
fi

if [ ! -f "$CACHE_IMG" ]; then
    if [ -n "$SPLASH_SRC" ]; then
        "$SCRIPT_DIR/build.sh" --splash "$SPLASH_SRC"
    else
        "$SCRIPT_DIR/build.sh"
    fi
elif [ -n "$SPLASH_SRC" ]; then
    python3 "$SCRIPT_DIR/tools/src/logo_gen.py" "$SPLASH_SRC" "$SPLASH_IMG"
fi

for part in boot cache splash system; do
    if [ ! -f "$BACKUP_DIR/$part.bin" ]; then
        run_edl r "$part" "$BACKUP_DIR/$part.bin"
    fi
done

if [ "$SKIP_USERDATA" -eq 0 ] && [ ! -f "$BACKUP_DIR/userdata.bin" ]; then
    run_edl r userdata "$BACKUP_DIR/userdata.bin"
fi

python3 "$SCRIPT_DIR/tools/src/unpack_bootimg.py" \
    --boot "$BACKUP_DIR/boot.bin" \
    --kernel "$UNPACK_KERNEL"

python3 "$SCRIPT_DIR/tools/src/pack_bootimg.py" \
    --kernel "$UNPACK_KERNEL" \
    --rootfs "$SCRIPT_DIR/rootfs/stock_rb_ramdisk" \
    --out "$BOOT_IMG" \
    --out-cpio "$SCRIPT_DIR/rootfs/stock_rb_ramdisk.cpio.gz"

python3 "$SCRIPT_DIR/tools/src/make_native_system.py" \
    --system-backup "$BACKUP_DIR/system.bin" \
    --out "$SYSTEM_IMG"

run_edl w boot "$BOOT_IMG"
run_edl w system "$SYSTEM_IMG"
run_edl w cache "$CACHE_IMG"
if [ -f "$SPLASH_IMG" ]; then
    run_edl w splash "$SPLASH_IMG"
fi
run_edl reset
