import argparse
import io
import os
import struct
from PIL import Image


def get_header(width, height, compressed, payload_len):
    blocks = (payload_len + 511) // 512
    hdr = struct.pack("<8sIIII", b"SPLASH!!", width, height, compressed, blocks)
    return hdr.ljust(512, b"\x00")


def encode_rle24(img):
    width, height = img.size
    raw = img.tobytes()
    pixels = [(raw[k], raw[k + 1], raw[k + 2]) for k in range(0, len(raw), 3)]
    out = bytearray()
    for y in range(height):
        row = pixels[y * width : (y + 1) * width]
        i = 0
        while i < width:
            if i + 1 < width and row[i] == row[i + 1]:
                run_len = 2
                while (
                    i + run_len < width
                    and run_len < 128
                    and row[i + run_len] == row[i]
                ):
                    run_len += 1
                r, g, b = row[i]
                out.append(0x80 | (run_len - 1))
                out.extend((b, g, r))
                i += run_len
            else:
                lit_start = i
                i += 1
                while i < width and (i - lit_start) < 128:
                    if i + 1 < width and row[i] == row[i + 1]:
                        break
                    i += 1
                lit_len = i - lit_start
                out.append(lit_len - 1)
                for p in range(lit_start, i):
                    r, g, b = row[p]
                    out.extend((b, g, r))
    return bytes(out)


def encode_rgb565(img):
    raw = img.tobytes()
    out = bytearray((len(raw) // 3) * 2)
    j = 0
    for k in range(0, len(raw), 3):
        r = raw[k]
        g = raw[k + 1]
        b = raw[k + 2]
        val = ((r & 0xF8) << 8) | ((g & 0xFC) << 3) | (b >> 3)
        out[j] = val & 0xFF
        out[j + 1] = val >> 8
        j += 2
    return bytes(out)


def prepare_image(image_path, width, height):
    img = Image.open(image_path)
    if img.mode == "P":
        img = img.convert("RGBA")
    elif img.mode == "L":
        img = img.convert("RGB")
    elif img.mode not in ("RGB", "RGBA"):
        img = img.convert("RGBA")

    canvas = Image.new("RGB", (width, height), (0, 0, 0))
    scale = min(width / img.width, height / img.height)
    new_w = max(1, int(round(img.width * scale)))
    new_h = max(1, int(round(img.height * scale)))
    if (new_w, new_h) != img.size:
        img = img.resize((new_w, new_h), Image.Resampling.LANCZOS)

    x_off = (width - new_w) // 2
    y_off = (height - new_h) // 2
    if img.mode == "RGBA":
        canvas.paste(img, (x_off, y_off), mask=img.split()[3])
    else:
        canvas.paste(img, (x_off, y_off))
    return canvas


def detect_orig_format(orig_path):
    with open(orig_path, "rb") as f:
        hdr = f.read(512)
        f.seek(0, os.SEEK_END)
        total_size = f.tell()
    if len(hdr) >= 20 and hdr[:8] == b"SPLASH!!":
        _, orig_w, orig_h, orig_type, _ = struct.unpack("<8sIIII", hdr[:24])
        compressed = 1 if orig_type == 1 else 0
        return total_size, compressed, orig_w, orig_h
    return total_size, 1, 240, 320


def make_logo_image(orig_path, image_path, width, height, out_path, mode):
    total_size, orig_compressed, orig_w, orig_h = detect_orig_format(orig_path)
    fmt = ("rle24" if orig_compressed == 1 else "raw") if mode is None else mode
    compressed = 1 if fmt == "rle24" else 0

    prepared = prepare_image(image_path, width, height)
    if fmt == "rle24":
        body = encode_rle24(prepared)
    elif fmt == "rgb565":
        body = encode_rgb565(prepared)
    else:
        r, g, b = prepared.split()
        body = Image.merge("RGB", (b, g, r)).tobytes()

    header = get_header(width, height, compressed, len(body))
    written = len(header) + len(body)
    if written > total_size:
        raise ValueError(
            f"Generated splash ({written} bytes) exceeds partition size ({total_size} bytes)"
        )

    pad_len = total_size - written
    with open(out_path, "wb") as f:
        f.write(header)
        f.write(body)
        if pad_len:
            f.write(b"\x00" * pad_len)

    print(
        f"orig=({orig_w}x{orig_h}, type={orig_compressed}, size={total_size}) -> "
        f"out={out_path} ({width}x{height}, fmt={fmt}, type={compressed}, payload={len(body)} bytes, total={total_size})"
    )


def main():
    p = argparse.ArgumentParser(description="Generate Qualcomm SPLASH!! image matching partition size")
    p.add_argument("splash_orig", help="Original splash partition image (for size and format auto-detection)")
    p.add_argument("image", help="Input PNG/JPEG/BMP/GIF image")
    p.add_argument("--width", type=int, default=240, help="Target panel width (default: 240)")
    p.add_argument("--height", type=int, default=320, help="Target panel height (default: 320)")
    p.add_argument("--out", default="splash.img", help="Output splash image path (default: splash.img)")
    p.add_argument("--raw", action="store_true", help="Force uncompressed BGR24 (type=0)")
    p.add_argument("--rle24", action="store_true", help="Force RLE24 compressed BGR24 (type=1)")
    p.add_argument("--rgb565", action="store_true", help="Force raw uncompressed RGB565LE (type=0)")
    args = p.parse_args()

    mode = "rgb565" if args.rgb565 else ("raw" if args.raw else ("rle24" if args.rle24 else None))
    make_logo_image(args.splash_orig, args.image, args.width, args.height, args.out, mode)


if __name__ == "__main__":
    main()
