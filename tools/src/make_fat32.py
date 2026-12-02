#!/usr/bin/env python3
import argparse
import os
import struct
import time
import zipfile

SECTOR_SIZE = 512
SPC = 2
CLUSTER_SIZE = SECTOR_SIZE * SPC
RESERVED_SECTORS = 32
NUM_FATS = 2
ROOT_CLUSTER = 2
EOC = 0x0FFFFFFF

ATTR_READ_ONLY = 0x01
ATTR_HIDDEN = 0x02
ATTR_SYSTEM = 0x04
ATTR_VOLUME_ID = 0x08
ATTR_DIRECTORY = 0x10
ATTR_ARCHIVE = 0x20
ATTR_LFN = 0x0F

SFN_VALID = set("ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789$%'-_@~`!(){}^#&")


def dos_datetime(ts=None):
    t = time.localtime(ts if ts is not None else time.time())
    year = max(1980, min(2107, t.tm_year))
    d_time = ((t.tm_hour & 0x1F) << 11) | ((t.tm_min & 0x3F) << 5) | ((t.tm_sec // 2) & 0x1F)
    d_date = (((year - 1980) & 0x7F) << 9) | ((t.tm_mon & 0x0F) << 5) | (t.tm_mday & 0x1F)
    return d_time, d_date


def lfn_checksum(sfn11):
    s = 0
    for b in sfn11:
        s = (((s & 1) << 7) + (s >> 1) + b) & 0xFF
    return s


def sanitize_sfn_part(s):
    out = []
    for ch in s.upper():
        if ch in SFN_VALID:
            out.append(ch)
        elif ch not in ". /\\[],;:=+\"<>|?*":
            out.append("_")
    return "".join(out)


def is_exact_83(name):
    if not name or name != name.upper() or name.startswith(".") or name.endswith("."):
        return False
    parts = name.split(".")
    if len(parts) > 2:
        return False
    base = parts[0]
    ext = parts[1] if len(parts) == 2 else ""
    if not base or len(base) > 8 or len(ext) > 3:
        return False
    return all(c in SFN_VALID for c in base) and all(c in SFN_VALID for c in ext)


def make_sfn(name, used_sfn):
    if is_exact_83(name):
        parts = name.split(".")
        base = parts[0].ljust(8)
        ext = (parts[1] if len(parts) == 2 else "").ljust(3)
        cand = (base + ext).encode("ascii")
        if cand not in used_sfn:
            used_sfn.add(cand)
            return cand, False
    if "." in name and not name.startswith("."):
        b_raw, e_raw = name.rsplit(".", 1)
    else:
        b_raw, e_raw = name.lstrip("."), ""
    base_clean = sanitize_sfn_part(b_raw) or "FILE"
    ext_clean = sanitize_sfn_part(e_raw)[:3]
    n = 1
    while True:
        suffix = f"~{n}"
        b = (base_clean[: max(1, 8 - len(suffix))] + suffix).ljust(8)
        e = ext_clean.ljust(3)
        cand = (b[:8] + e[:3]).encode("ascii")
        if cand not in used_sfn:
            used_sfn.add(cand)
            return cand, True
        n += 1


def encode_lfn_entries(name, sfn11):
    csum = lfn_checksum(sfn11)
    u16 = [ord(c) for c in name]
    if len(u16) % 13 != 0:
        u16.append(0x0000)
        while len(u16) % 13 != 0:
            u16.append(0xFFFF)
    chunks = [u16[i : i + 13] for i in range(0, len(u16), 13)]
    entries = []
    total = len(chunks)
    for idx in range(total, 0, -1):
        c = chunks[idx - 1]
        seq = idx | (0x40 if idx == total else 0)
        raw = bytearray()
        raw.append(seq)
        raw.extend(struct.pack("<5H", *c[0:5]))
        raw.append(ATTR_LFN)
        raw.append(0)
        raw.append(csum)
        raw.extend(struct.pack("<6H", *c[5:11]))
        raw.extend(struct.pack("<H", 0))
        raw.extend(struct.pack("<2H", *c[11:13]))
        entries.append(bytes(raw))
    return b"".join(entries)


def encode_sfn_entry(sfn11, attr, clus, size, d_time, d_date):
    return struct.pack(
        "<11sBBBHHHHHHHI",
        sfn11,
        attr,
        0,
        0,
        d_time,
        d_date,
        d_date,
        (clus >> 16) & 0xFFFF,
        d_time,
        d_date,
        clus & 0xFFFF,
        size,
    )


class TreeDir:
    def __init__(self, name=""):
        self.name = name
        self.dirs = {}
        self.files = {}


def add_path(root, rel_parts, data=None, is_dir=False):
    cur = root
    for part in rel_parts[:-1]:
        if part not in cur.dirs:
            cur.dirs[part] = TreeDir(part)
        cur = cur.dirs[part]
    leaf = rel_parts[-1]
    if is_dir:
        if leaf not in cur.dirs:
            cur.dirs[leaf] = TreeDir(leaf)
    else:
        cur.files[leaf] = data if data is not None else b""


def compute_geometry(total_sectors):
    fat_sectors = 1
    while True:
        data_sectors = total_sectors - RESERVED_SECTORS - NUM_FATS * fat_sectors
        cluster_count = data_sectors // SPC
        needed_fat_bytes = (cluster_count + 2) * 4
        next_fat = (needed_fat_bytes + SECTOR_SIZE - 1) // SECTOR_SIZE
        if next_fat == fat_sectors:
            return fat_sectors, cluster_count
        fat_sectors = next_fat


class Fat32Image:
    def __init__(self, size_mb, label):
        self.label = label[:11].upper().ljust(11)
        self.total_sectors = (size_mb * 1024 * 1024) // SECTOR_SIZE
        self.fat_sectors, self.cluster_count = compute_geometry(self.total_sectors)
        if self.cluster_count < 65525:
            raise ValueError(f"Cluster count {self.cluster_count} too small for FAT32")
        self.data_start_sector = RESERVED_SECTORS + NUM_FATS * self.fat_sectors
        self.img = bytearray(self.total_sectors * SECTOR_SIZE)
        self.fat = [0] * (self.cluster_count + 2)
        self.fat[0] = 0x0FFFFFF8
        self.fat[1] = EOC
        self.fat[ROOT_CLUSTER] = EOC
        self.next_clus = ROOT_CLUSTER + 1
        self.d_time, self.d_date = dos_datetime()

    def alloc_chain(self, count):
        if count == 0:
            return 0
        if self.next_clus + count - 1 > self.cluster_count + 1:
            raise RuntimeError("FAT32 image out of space")
        first = self.next_clus
        for i in range(count):
            c = first + i
            self.fat[c] = c + 1 if i + 1 < count else EOC
        self.next_clus += count
        return first

    def write_cluster_data(self, first_clus, data):
        if first_clus == 0:
            return
        clus = first_clus
        pos = 0
        while True:
            off = (self.data_start_sector + (clus - 2) * SPC) * SECTOR_SIZE
            chunk = data[pos : pos + CLUSTER_SIZE]
            if chunk:
                self.img[off : off + len(chunk)] = chunk
            nxt = self.fat[clus]
            if nxt >= 0x0FFFFFF8 or nxt == 0:
                break
            clus = nxt
            pos += CLUSTER_SIZE

    def build_tree(self, node, parent_clus=0, is_root=True):
        dir_clus = ROOT_CLUSTER if is_root else self.alloc_chain(1)
        raw = bytearray()
        if is_root:
            raw.extend(
                encode_sfn_entry(
                    self.label.encode("ascii"),
                    ATTR_VOLUME_ID,
                    0,
                    0,
                    self.d_time,
                    self.d_date,
                )
            )
        else:
            raw.extend(encode_sfn_entry(b".          ", ATTR_DIRECTORY, dir_clus, 0, self.d_time, self.d_date))
            dotdot_clus = 0 if parent_clus == ROOT_CLUSTER else parent_clus
            raw.extend(encode_sfn_entry(b"..         ", ATTR_DIRECTORY, dotdot_clus, 0, self.d_time, self.d_date))

        used_sfn = {b".          ", b"..         "}

        for dname in sorted(node.dirs.keys()):
            sub_clus = self.build_tree(node.dirs[dname], dir_clus, is_root=False)
            sfn11, needs_lfn = make_sfn(dname, used_sfn)
            if needs_lfn or dname != dname.upper():
                raw.extend(encode_lfn_entries(dname, sfn11))
            raw.extend(encode_sfn_entry(sfn11, ATTR_DIRECTORY, sub_clus, 0, self.d_time, self.d_date))

        for fname in sorted(node.files.keys()):
            fdata = node.files[fname]
            if fdata:
                nclus = (len(fdata) + CLUSTER_SIZE - 1) // CLUSTER_SIZE
                fclus = self.alloc_chain(nclus)
                self.write_cluster_data(fclus, fdata)
            else:
                fclus = 0
            sfn11, needs_lfn = make_sfn(fname, used_sfn)
            if needs_lfn or fname != fname.upper():
                raw.extend(encode_lfn_entries(fname, sfn11))
            raw.extend(encode_sfn_entry(sfn11, ATTR_ARCHIVE, fclus, len(fdata), self.d_time, self.d_date))

        need_clus = max(1, (len(raw) + CLUSTER_SIZE - 1) // CLUSTER_SIZE)
        if need_clus > 1:
            tail = self.alloc_chain(need_clus - 1)
            self.fat[dir_clus] = tail
        self.write_cluster_data(dir_clus, bytes(raw))
        return dir_clus

    def finalize(self):
        boot = bytearray(SECTOR_SIZE)
        boot[0:3] = b"\xeb\x58\x90"
        boot[3:11] = b"MSWIN4.1"
        struct.pack_into(
            "<HBHBHHBHHHII",
            boot,
            11,
            SECTOR_SIZE,
            SPC,
            RESERVED_SECTORS,
            NUM_FATS,
            0,
            0,
            0xF8,
            0,
            63,
            255,
            0,
            self.total_sectors,
        )
        struct.pack_into(
            "<IHHIHH",
            boot,
            36,
            self.fat_sectors,
            0,
            0,
            ROOT_CLUSTER,
            1,
            6,
        )
        struct.pack_into(
            "<BBBI11s8s",
            boot,
            64,
            0x80,
            0,
            0x29,
            0x52423633,
            self.label.encode("ascii"),
            b"FAT32   ",
        )
        boot[510:512] = b"\x55\xaa"

        free_cnt = (self.cluster_count + 2) - self.next_clus
        fsinfo = bytearray(SECTOR_SIZE)
        struct.pack_into("<I", fsinfo, 0, 0x41615252)
        struct.pack_into("<I", fsinfo, 484, 0x61417272)
        struct.pack_into("<I", fsinfo, 488, free_cnt)
        struct.pack_into("<I", fsinfo, 492, self.next_clus)
        struct.pack_into("<I", fsinfo, 508, 0xAA550000)

        self.img[0:512] = boot
        self.img[512:1024] = fsinfo
        self.img[6 * 512 : 7 * 512] = boot
        self.img[7 * 512 : 8 * 512] = fsinfo

        fat_bytes = struct.pack(f"<{len(self.fat)}I", *self.fat)
        fat1_off = RESERVED_SECTORS * SECTOR_SIZE
        fat2_off = (RESERVED_SECTORS + self.fat_sectors) * SECTOR_SIZE
        self.img[fat1_off : fat1_off + len(fat_bytes)] = fat_bytes
        self.img[fat2_off : fat2_off + len(fat_bytes)] = fat_bytes
        return self.img


def ingest_dir(tree_root, src_dir, dest_prefix):
    for root, dirs, files in os.walk(src_dir):
        rel = os.path.relpath(root, src_dir)
        base_parts = list(dest_prefix)
        if rel != ".":
            base_parts.extend(rel.split(os.sep))
        for d in dirs:
            add_path(tree_root, base_parts + [d], is_dir=True)
        for f in files:
            with open(os.path.join(root, f), "rb") as fh:
                add_path(tree_root, base_parts + [f], data=fh.read(), is_dir=False)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--zip", required=True)
    p.add_argument("--binary", default=None)
    p.add_argument("--overlay", default=None)
    p.add_argument("--out", required=True)
    p.add_argument("--size-mb", type=int, default=128)
    p.add_argument("--label", default="RBROOT")
    args = p.parse_args()

    tree = TreeDir()
    for d in ("Playlists", "Recordings", "microSD", "Internal"):
        add_path(tree, ["rockbox_root", d], is_dir=True)

    with zipfile.ZipFile(args.zip, "r") as zf:
        for info in zf.infolist():
            parts = [pt for pt in info.filename.strip("/").split("/") if pt and pt != "."]
            if not parts:
                continue
            if info.is_dir():
                add_path(tree, ["rockbox_root"] + parts, is_dir=True)
            else:
                add_path(tree, ["rockbox_root"] + parts, data=zf.read(info.filename), is_dir=False)

    if args.binary:
        with open(args.binary, "rb") as fh:
            add_path(tree, ["rockbox_root", ".rockbox", "rockbox.nokia6300"], data=fh.read(), is_dir=False)

    if args.overlay and os.path.isdir(args.overlay):
        ingest_dir(tree, args.overlay, ["rockbox_root"])

    image = Fat32Image(args.size_mb, args.label)
    image.build_tree(tree, is_root=True)
    raw = image.finalize()
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    with open(args.out, "wb") as fh:
        fh.write(raw)
    print(f"Wrote {args.out}: {len(raw)} bytes ({image.cluster_count} clusters, FAT32)")


if __name__ == "__main__":
    main()
