#!/usr/bin/env python3
import argparse
import os
import struct
from PIL import Image, ImageOps

WIDTH = 240
HEIGHT = 320
SPLASH_PART_BYTES = 10485760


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


def prepare_image(image_path):
    img = Image.open(image_path)
    if img.mode == "RGBA" or "transparency" in img.info:
        rgba = img.convert("RGBA")
        bg = Image.new("RGBA", rgba.size, (0, 0, 0, 255))
        img = Image.alpha_composite(bg, rgba).convert("RGB")
    elif img.mode != "RGB":
        img = img.convert("RGB")
    return ImageOps.fit(img, (WIDTH, HEIGHT), method=Image.Resampling.LANCZOS)


def make_logo_image(image_path, out_path):
    body = encode_rgb565(prepare_image(image_path))
    blocks = (len(body) + 511) // 512
    header = struct.pack("<8sIIII", b"SPLASH!!", WIDTH, HEIGHT, 0, blocks).ljust(512, b"\x00")
    written = len(header) + len(body)
    if written > SPLASH_PART_BYTES:
        raise ValueError(f"Generated splash ({written} bytes) exceeds {SPLASH_PART_BYTES} bytes")
    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    with open(out_path, "wb") as f:
        f.write(header)
        f.write(body)
        f.write(b"\x00" * (SPLASH_PART_BYTES - written))
    print(f"Wrote {out_path}: {WIDTH}x{HEIGHT} RGB565LE ({len(body)} bytes, blocks={blocks}, total={SPLASH_PART_BYTES})")


def main():
    p = argparse.ArgumentParser(description="Create a 240x320 RGB565 boot splash image")
    p.add_argument("image", help="Input PNG/JPEG/BMP image (center-cropped to 240x320)")
    p.add_argument("out", nargs="?", default="rootfs/splash.img", help="Output splash path (default: rootfs/splash.img)")
    args = p.parse_args()
    make_logo_image(args.image, args.out)


if __name__ == "__main__":
    main()
