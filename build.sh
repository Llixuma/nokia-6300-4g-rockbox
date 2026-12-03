#!/bin/sh
set -eu

SCRIPT_DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
OVERLAY=""
SPLASH=""

while [ $# -gt 0 ]; do
    case "$1" in
        --overlay)
            OVERLAY="${2:-}"
            shift 2
            ;;
        --splash)
            SPLASH="${2:-}"
            shift 2
            ;;
        *)
            printf 'Usage: %s [--overlay <dir>] [--splash <image>]\n' "$0" >&2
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

ensure_toolchain() {
    if [ -n "${NOKIA6300_SDK_PATH:-}" ] || [ -x "$SCRIPT_DIR/tools/toolchain/bin/arm-linux-musleabihf-gcc" ]; then
        return 0
    fi
    mkdir -p "$SCRIPT_DIR/tools/toolchain"
    curl -fsSL https://musl.cc/arm-linux-musleabihf-cross.tgz | tar -xz --strip-components=1 -C "$SCRIPT_DIR/tools/toolchain"
}

ensure_sysroot() {
    if [ -n "${NOKIA6300_SYSROOT_PATH:-}" ] || [ -f "$SCRIPT_DIR/tools/sysroot/usr/include/alsa/asoundlib.h" ]; then
        return 0
    fi
    SYS_DEST="$SCRIPT_DIR/tools/sysroot"
    mkdir -p "$SYS_DEST"
    python3 - "$SYS_DEST" <<'EOF'
import io
import os
import sys
import tarfile
import urllib.request
import zlib

dest = sys.argv[1]
base = "https://dl-cdn.alpinelinux.org/alpine/v3.20/main/armv7"
pkgs = {"musl", "musl-dev", "alsa-lib", "alsa-lib-dev", "linux-headers"}

idx_raw = urllib.request.urlopen(f"{base}/APKINDEX.tar.gz").read()
with tarfile.open(fileobj=io.BytesIO(idx_raw), mode="r:gz") as tf:
    idx_txt = tf.extractfile("APKINDEX").read().decode("utf-8", errors="replace")

found = {}
for stanza in idx_txt.strip().split("\n\n"):
    meta = {}
    for line in stanza.splitlines():
        if ":" in line:
            k, v = line.split(":", 1)
            meta[k] = v
    name = meta.get("P")
    if name in pkgs and name not in found:
        found[name] = f"{name}-{meta['V']}.apk"

missing = pkgs - set(found)
if missing:
    raise RuntimeError(f"Missing Alpine packages: {sorted(missing)}")

for name in sorted(found):
    apk_bytes = urllib.request.urlopen(f"{base}/{found[name]}").read()
    pos = 0
    while pos < len(apk_bytes):
        dec = zlib.decompressobj(16 + zlib.MAX_WBITS)
        chunk = dec.decompress(apk_bytes[pos:]) + dec.flush()
        pos = len(apk_bytes) - len(dec.unused_data)
        with tarfile.open(fileobj=io.BytesIO(chunk), mode="r:") as tf:
            for m in tf.getmembers():
                if m.name.startswith("."):
                    continue
                target = os.path.join(dest, m.name)
                if m.isdir():
                    os.makedirs(target, exist_ok=True)
                elif m.issym():
                    os.makedirs(os.path.dirname(target), exist_ok=True)
                    if os.path.lexists(target):
                        os.unlink(target)
                    os.symlink(m.linkname, target)
                elif m.islnk():
                    src_link = os.path.join(dest, m.linkname)
                    os.makedirs(os.path.dirname(target), exist_ok=True)
                    if os.path.lexists(target):
                        os.unlink(target)
                    if os.path.exists(src_link):
                        os.link(src_link, target)
                elif m.isreg():
                    os.makedirs(os.path.dirname(target), exist_ok=True)
                    with open(target, "wb") as out:
                        out.write(tf.extractfile(m).read())
                    os.chmod(target, m.mode & 0o777)
EOF
}

ensure_toolchain
ensure_sysroot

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

if [ -n "$SPLASH" ]; then
    python3 "$SCRIPT_DIR/tools/src/logo_gen.py" "$SPLASH" "$SCRIPT_DIR/rootfs/splash.img"
fi
