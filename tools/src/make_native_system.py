#!/usr/bin/env python3
import argparse
import os
import re
import shutil
import struct
import subprocess
import tempfile

MODULES = [
    "lcd.ko",
    "audio_adsp_loader.ko",
    "audio_analog_cdc.ko",
    "audio_apr.ko",
    "audio_digital_cdc.ko",
    "audio_machine_int_msm8909.ko",
    "audio_mbhc.ko",
    "audio_platform.ko",
    "audio_q6.ko",
    "audio_q6_notifier.ko",
    "audio_stub.ko",
    "audio_wcd9xxx.ko",
    "audio_wcd_core.ko",
]

REQUIRED_BINS = [
    "bin/linker",
    "bin/sh",
    "bin/toolbox",
    "bin/toybox",
    "bin/rmt_storage",
    "bin/qseecomd",
    "bin/pm-service",
]

OPTIONAL_BINS = [
    "bin/grep",
    "bin/irsc_util",
    "bin/time_daemon",
    "bin/qcom-system-daemon",
    "bin/qrngd",
    "bin/qrngp",
    "bin/mm-qcamera-daemon",
    "vendor/bin/thermal-engine",
]

OPTIONAL_LIBS = [
    "lib/libmmcamera_interface.so",
    "vendor/lib/libmmcamera_bf20a1.so",
    "vendor/lib/libchromatix_bf20a1_common.so",
    "vendor/lib/libchromatix_bf20a1_preview.so",
]

OPTIONAL_FILES = [
    "etc/sec_config",
    "etc/init.qcom.post_boot.sh",
    "etc/init.qcom.early_boot.sh",
    "etc/init.qcom.efs.sync.sh",
    "etc/init.qcom.audio.sh",
    "etc/init.qcom.usb.sh",
    "etc/init.qcom.zram.sh",
    "etc/init.qcom.debug.sh",
    "etc/firmware/a225_pfp.fw",
    "etc/firmware/a225_pm4.fw",
    "etc/firmware/a225p5_pm4.fw",
    "etc/firmware/a300_pfp.fw",
    "etc/firmware/a300_pm4.fw",
    "etc/firmware/a330_pfp.fw",
    "etc/firmware/a330_pm4.fw",
    "etc/firmware/a420_pfp.fw",
    "etc/firmware/a420_pm4.fw",
    "etc/firmware/cpp_firmware_v1_1_1.fw",
    "etc/firmware/cpp_firmware_v1_1_6.fw",
    "etc/firmware/cpp_firmware_v1_2_0.fw",
    "etc/firmware/cpp_firmware_v1_4_0.fw",
    "etc/firmware/leia_pfp_470.fw",
    "etc/firmware/leia_pm4_470.fw",
]


def run_debugfs(img, cmd):
    p = subprocess.run(
        ["debugfs", "-R", cmd, img],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    return p.returncode, p.stdout, p.stderr


def list_dir(img, rel_dir):
    rc, out, _ = run_debugfs(img, f"ls -l {rel_dir}")
    entries = {}
    if rc != 0:
        return entries
    for line in out.splitlines():
        m = re.match(r"^\s*\d+\s+([0-7]+)\s+\(\d+\)\s+\d+\s+\d+\s+\d+\s+.{17}\s+(.+)$", line)
        if not m:
            continue
        mode = int(m.group(1), 8)
        name = m.group(2).strip()
        if name in (".", ".."):
            continue
        entries[name] = mode
    return entries


def read_symlink_target(img, rel_path):
    rc, out, _ = run_debugfs(img, f"stat {rel_path}")
    if rc != 0:
        return None
    m = re.search(r'Fast link dest:\s+"([^"]+)"', out)
    if m:
        return m.group(1)
    return None


def dump_file(img, rel_path, dst_path, mode):
    os.makedirs(os.path.dirname(dst_path), exist_ok=True)
    rc, _, err = run_debugfs(img, f"dump {rel_path} {dst_path}")
    if rc != 0 or not os.path.isfile(dst_path):
        raise RuntimeError(f"debugfs failed dumping {rel_path}: {err.strip()}")
    os.chmod(dst_path, mode)


def extract_entry(img, rel_path, staging, default_mode=0o755):
    parent = os.path.dirname(rel_path) or "."
    name = os.path.basename(rel_path)
    entries = list_dir(img, parent)
    if name not in entries:
        return None
    raw_mode = entries[name]
    dst = os.path.join(staging, rel_path)
    if (raw_mode & 0o170000) == 0o120000:
        target = read_symlink_target(img, rel_path)
        if not target:
            return None
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        if os.path.lexists(dst):
            os.unlink(dst)
        os.symlink(target, dst)
        resolved = target if target.startswith("/") else os.path.normpath(os.path.join(parent, target))
        resolved = resolved.lstrip("/")
        if resolved != rel_path and not os.path.exists(os.path.join(staging, resolved)):
            extract_entry(img, resolved, staging, default_mode)
        return dst
    dump_file(img, rel_path, dst, raw_mode & 0o777 or default_mode)
    return dst


def elf32_needed(path):
    if not os.path.isfile(path) or os.path.islink(path):
        return []
    with open(path, "rb") as f:
        data = f.read()
    if len(data) < 52 or data[:4] != b"\x7fELF" or data[4] != 1 or data[5] != 1:
        return []
    e_shoff = struct.unpack_from("<I", data, 32)[0]
    e_shentsize, e_shnum = struct.unpack_from("<HH", data, 46)
    if e_shoff == 0 or e_shnum == 0 or e_shentsize < 40:
        return []
    sections = []
    for i in range(e_shnum):
        off = e_shoff + i * e_shentsize
        if off + 40 > len(data):
            break
        sections.append(struct.unpack_from("<IIIIIIIIII", data, off))
    dyn_secs = [s for s in sections if s[1] == 6]
    needed = []
    for s in dyn_secs:
        d_off, d_size, d_link = s[4], s[5], s[6]
        if d_link >= len(sections):
            continue
        str_off, str_size = sections[d_link][4], sections[d_link][5]
        strtab = data[str_off : str_off + str_size]
        for pos in range(d_off, min(len(data), d_off + d_size), 8):
            tag, val = struct.unpack_from("<Ii", data, pos)
            if tag == 0:
                break
            if tag == 1 and 0 <= val < len(strtab):
                end = strtab.find(b"\x00", val)
                if end > val:
                    needed.append(strtab[val:end].decode("ascii", errors="ignore"))
    for m in re.findall(rb"[A-Za-z0-9_+.-]+\.so(?:\.[0-9]+)*", data):
        name = m.decode("ascii", errors="ignore")
        if name not in needed:
            needed.append(name)
    return needed


def resolve_libs(img, staging, seed_paths):
    queue = list(seed_paths)
    seen_libs = set()
    lib_dirs = {
        "lib": list_dir(img, "lib"),
        "vendor/lib": list_dir(img, "vendor/lib"),
    }
    while queue:
        cur = queue.pop(0)
        for libname in elf32_needed(cur):
            if libname in seen_libs:
                continue
            seen_libs.add(libname)
            for ldir, entries in lib_dirs.items():
                if libname in entries:
                    extracted = extract_entry(img, f"{ldir}/{libname}", staging, 0o644)
                    if extracted and not os.path.islink(extracted):
                        queue.append(extracted)
                    break


def extract_group(img, staging, paths, mode, required=False):
    out = []
    for rel in paths:
        dst = extract_entry(img, rel, staging, mode)
        if not dst:
            if required:
                raise RuntimeError(f"Required entry missing in {img}: {rel}")
            continue
        out.append(dst)
    return out


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--system-backup", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--size-mb", type=int, default=48)
    args = p.parse_args()

    if not os.path.isfile(args.system_backup):
        raise FileNotFoundError(args.system_backup)

    with tempfile.TemporaryDirectory() as staging:
        for d in ("bin", "etc", "lib/modules", "vendor/bin", "vendor/lib"):
            os.makedirs(os.path.join(staging, d), exist_ok=True)

        extracted_elfs = []
        extracted_elfs.extend(extract_group(args.system_backup, staging, REQUIRED_BINS, 0o755, required=True))
        extracted_elfs.extend(extract_group(args.system_backup, staging, OPTIONAL_BINS, 0o755))
        extracted_elfs.extend(extract_group(args.system_backup, staging, OPTIONAL_LIBS, 0o644))

        bin_entries = list_dir(args.system_backup, "bin")
        present_bins = set(os.listdir(os.path.join(staging, "bin")))
        for name, raw_mode in bin_entries.items():
            if (raw_mode & 0o170000) == 0o120000 and name not in present_bins:
                target = read_symlink_target(args.system_backup, f"bin/{name}")
                if target and target in present_bins:
                    os.symlink(target, os.path.join(staging, "bin", name))

        for mod in MODULES:
            rel = f"lib/modules/{mod}"
            if not extract_entry(args.system_backup, rel, staging, 0o644):
                raise RuntimeError(f"Required kernel module missing in {args.system_backup}: {rel}")

        for rel in OPTIONAL_FILES:
            mode = 0o755 if rel.endswith(".sh") else 0o644
            extract_entry(args.system_backup, rel, staging, mode)

        with open(os.path.join(staging, "build.prop"), "w", encoding="utf-8") as fh:
            fh.write("ro.product.model=Nokia 6300 4G\nro.product.manufacturer=HMD Global\n")
        os.chmod(os.path.join(staging, "build.prop"), 0o644)

        resolve_libs(args.system_backup, staging, extracted_elfs)

        repo_root = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
        sdk_root = os.environ.get("NOKIA6300_SDK_PATH") or os.path.join(repo_root, "tools", "toolchain")
        cam_src = os.path.join(repo_root, "tools", "src", "cam_bridge.c")
        cc = os.path.join(sdk_root, "bin", "arm-linux-musleabihf-gcc")
        libc_so = os.path.join(staging, "lib", "libc.so")
        libdl_so = os.path.join(staging, "lib", "libdl.so")
        if os.path.isfile(cam_src) and os.path.isfile(cc) and os.path.isfile(libc_so) and os.path.isfile(libdl_so):
            cam_dst = os.path.join(staging, "bin", "cam_bridge")
            subprocess.check_call(
                [
                    cc,
                    "-O2",
                    "-nostdlib",
                    "-fPIC",
                    "-pie",
                    "-Wl,--dynamic-linker=/system/bin/linker",
                    "-Wl,--allow-shlib-undefined",
                    cam_src,
                    libc_so,
                    libdl_so,
                    "-o",
                    cam_dst,
                ]
            )
            os.chmod(cam_dst, 0o755)

        total_files = sum(len(files) for _, _, files in os.walk(staging))
        total_bytes = sum(
            os.path.getsize(os.path.join(root, f))
            for root, _, files in os.walk(staging)
            for f in files
            if not os.path.islink(os.path.join(root, f))
        )

        os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
        if os.path.exists(args.out):
            os.unlink(args.out)

        cmd = [
            "mke2fs",
            "-t",
            "ext4",
            "-L",
            "system",
            "-O",
            "^64bit,^metadata_csum,^orphan_file",
            "-d",
            staging,
            args.out,
            f"{args.size_mb}M",
        ]
        subprocess.check_call(cmd, stdout=subprocess.DEVNULL)
        print(
            f"Wrote {args.out}: {args.size_mb} MiB ext4 "
            f"({total_files} entries, {total_bytes / (1024 * 1024):.1f} MiB payload)"
        )


if __name__ == "__main__":
    main()
