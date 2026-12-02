#!/usr/bin/env python3
import argparse
import os
import struct


def unpack_bootimg(boot_path, kernel_path, ramdisk_path=None):
    with open(boot_path, "rb") as f:
        data = f.read()
    if len(data) < 2048 or data[:8] != b"ANDROID!":
        raise ValueError(f"Not an Android boot image: {boot_path}")
    _, ksize, _, rsize, _, _, _, _, pagesize = struct.unpack("<8sIIIIIIII", data[:40])
    if pagesize == 0:
        raise ValueError(f"Invalid page size in {boot_path}")

    def aligned(n):
        return ((n + pagesize - 1) // pagesize) * pagesize

    k_off = pagesize
    r_off = k_off + aligned(ksize)
    os.makedirs(os.path.dirname(os.path.abspath(kernel_path)), exist_ok=True)
    with open(kernel_path, "wb") as f:
        f.write(data[k_off : k_off + ksize])
    if ramdisk_path:
        os.makedirs(os.path.dirname(os.path.abspath(ramdisk_path)), exist_ok=True)
        with open(ramdisk_path, "wb") as f:
            f.write(data[r_off : r_off + rsize])


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--boot", required=True)
    p.add_argument("--kernel", required=True)
    p.add_argument("--ramdisk", default=None)
    args = p.parse_args()
    unpack_bootimg(args.boot, args.kernel, args.ramdisk)


if __name__ == "__main__":
    main()
