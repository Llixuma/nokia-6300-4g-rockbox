#!/usr/bin/env python3
import argparse
import gzip
import hashlib
import io
import os
import stat
import struct

CMDLINE = (
    "console=ttyMSM0,115200,n8 androidboot.console=ttyMSM0 "
    "androidboot.hardware=qcom msm_rtb.filter=0x237 ehci-hcd.park=3 "
    "androidboot.bootdevice=7824900.sdhci lpm_levels.sleep_disabled=1 "
    "msm_poweroff.download_mode=0 "
    "androidboot.selinux=permissive enforcing=0"
)


def cpio_entry(name, mode, data=b"", rdev=(0, 0), ino=1, mtime=0):
    name_bytes = name.encode("utf-8") + b"\x00"
    nlink = 2 if stat.S_ISDIR(mode) else 1
    filesize = len(data)
    rmajor, rminor = rdev
    hdr = (
        f"070701"
        f"{ino:08X}"
        f"{mode:08X}"
        f"{0:08X}"
        f"{0:08X}"
        f"{nlink:08X}"
        f"{mtime:08X}"
        f"{filesize:08X}"
        f"{3:08X}"
        f"{1:08X}"
        f"{rmajor:08X}"
        f"{rminor:08X}"
        f"{len(name_bytes):08X}"
        f"{0:08X}"
    ).encode("ascii")
    out = bytearray(hdr)
    out.extend(name_bytes)
    while len(out) % 4 != 0:
        out.append(0)
    if filesize:
        out.extend(data)
        while len(out) % 4 != 0:
            out.append(0)
    return bytes(out)


def build_cpio_gz(rootfs_dir):
    buf = bytearray()
    ino = 1
    injected = False
    has_dev = False

    def emit_dev_nodes():
        nonlocal ino, injected
        if injected:
            return
        buf.extend(cpio_entry("dev/console", stat.S_IFCHR | 0o600, rdev=(5, 1), ino=ino))
        ino += 1
        buf.extend(cpio_entry("dev/null", stat.S_IFCHR | 0o666, rdev=(1, 3), ino=ino))
        ino += 1
        injected = True

    entries = []
    for root, dirs, files in os.walk(rootfs_dir):
        dirs.sort()
        files.sort()
        rel_root = os.path.relpath(root, rootfs_dir)
        for d in dirs:
            p = os.path.join(root, d)
            rel = d if rel_root == "." else os.path.join(rel_root, d)
            entries.append((rel, p))
        for f in files:
            p = os.path.join(root, f)
            rel = f if rel_root == "." else os.path.join(rel_root, f)
            entries.append((rel, p))

    buf.extend(cpio_entry(".", stat.S_IFDIR | 0o755, ino=ino))
    ino += 1

    for rel, path in entries:
        if rel in ("dev/console", "dev/null"):
            continue
        st = os.lstat(path)
        if stat.S_ISDIR(st.st_mode):
            buf.extend(cpio_entry(rel, stat.S_IFDIR | (st.st_mode & 0o777), ino=ino))
            ino += 1
            if rel == "dev":
                has_dev = True
                emit_dev_nodes()
        elif stat.S_ISLNK(st.st_mode):
            target = os.readlink(path).encode("utf-8")
            buf.extend(cpio_entry(rel, stat.S_IFLNK | 0o777, data=target, ino=ino))
            ino += 1
        elif stat.S_ISREG(st.st_mode):
            with open(path, "rb") as fh:
                data = fh.read()
            buf.extend(cpio_entry(rel, stat.S_IFREG | (st.st_mode & 0o777), data=data, ino=ino))
            ino += 1

    if not has_dev:
        buf.extend(cpio_entry("dev", stat.S_IFDIR | 0o755, ino=ino))
        ino += 1
        emit_dev_nodes()

    buf.extend(cpio_entry("TRAILER!!!", 0, ino=0))
    while len(buf) % 512 != 0:
        buf.append(0)

    out_gz = io.BytesIO()
    with gzip.GzipFile(fileobj=out_gz, mode="wb", compresslevel=9, mtime=0) as gz:
        gz.write(buf)
    return out_gz.getvalue()


def align_page(data, pagesize=2048):
    rem = len(data) % pagesize
    if rem:
        return data + b"\x00" * (pagesize - rem)
    return data


def pack_bootimg(kernel_path, rootfs_dir, out_img, out_cpio=None, cmdline=CMDLINE):
    with open(kernel_path, "rb") as f:
        kernel = f.read()
    ramdisk = build_cpio_gz(rootfs_dir)
    if out_cpio:
        with open(out_cpio, "wb") as f:
            f.write(ramdisk)

    pagesize = 2048
    kaddr = 0x80008000
    raddr = 0x81000000
    saddr = 0x80F00000
    taddr = 0x80000100

    sha = hashlib.sha1()
    sha.update(kernel)
    sha.update(struct.pack("<I", len(kernel)))
    sha.update(ramdisk)
    sha.update(struct.pack("<I", len(ramdisk)))
    sha.update(b"")
    sha.update(struct.pack("<I", 0))
    digest = sha.digest() + b"\x00" * 12

    cmd_bytes = cmdline.encode("ascii")[:511]
    hdr = struct.pack(
        "<8sIIIIIIIIII16s512s32s",
        b"ANDROID!",
        len(kernel),
        kaddr,
        len(ramdisk),
        raddr,
        0,
        saddr,
        taddr,
        pagesize,
        0,
        0,
        b"",
        cmd_bytes.ljust(512, b"\x00"),
        digest,
    )
    hdr = hdr.ljust(pagesize, b"\x00")
    img = hdr + align_page(kernel, pagesize) + align_page(ramdisk, pagesize)
    with open(out_img, "wb") as f:
        f.write(img)
    print(f"Wrote {out_img}: total={len(img)} kernel={len(kernel)} ramdisk={len(ramdisk)}")


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--kernel", required=True)
    p.add_argument("--rootfs", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--out-cpio", default=None)
    p.add_argument("--cmdline", default=CMDLINE)
    args = p.parse_args()
    pack_bootimg(args.kernel, args.rootfs, args.out, args.out_cpio, args.cmdline)


if __name__ == "__main__":
    main()
