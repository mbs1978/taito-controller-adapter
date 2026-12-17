#!/usr/bin/env python3
"""Generate crisp pure-Python Taito Cab Studio app icons (.png, .ico, and macOS .icns)."""

from __future__ import annotations

import argparse
import math
from pathlib import Path
import struct
import subprocess
import tempfile
import zlib


def _png_chunk(tag: bytes, data: bytes) -> bytes:
    return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)


def render_studio_icon_rgba(size: int) -> bytes:
    """Render a minimal rounded-square Shinkansen cab telemetry icon at NxN RGBA."""
    buf = bytearray(size * size * 4)
    c = (size - 1) / 2.0
    r_outer = size * 0.44
    corner = size * 0.16

    for y in range(size):
        ny = (y - c) / max(1.0, size * 0.5)
        for x in range(size):
            nx = (x - c) / max(1.0, size * 0.5)
            # Rounded-square SDF
            ax = abs(x - c) - (r_outer - corner)
            ay = abs(y - c) - (r_outer - corner)
            outside = math.hypot(max(ax, 0.0), max(ay, 0.0)) + min(max(ax, ay), 0.0) - corner

            idx = (y * size + x) * 4
            if outside > 1.0:
                buf[idx : idx + 4] = b"\x00\x00\x00\x00"
                continue

            alpha = 255 if outside <= 0.0 else int(max(0.0, min(255.0, (1.0 - outside) * 255.0)))

            # Deep Neo-Zen slate gradient
            t = max(0.0, min(1.0, (y / max(1, size - 1))))
            r = int(13 + 12 * (1.0 - t))
            g = int(20 + 22 * (1.0 - t))
            b = int(30 + 26 * (1.0 - t))

            # Subtle border rim
            if -size * 0.025 <= outside <= 0.0:
                r, g, b = 78, 152, 134

            # Speedometer / ATC arc
            dist = math.hypot(nx, ny - 0.05)
            ang = math.atan2(ny - 0.05, nx)
            in_arc = 0.52 <= dist <= 0.64 and (-2.45 <= ang <= -0.69 or 0.69 <= ang <= 2.45)
            # Top progress highlight
            in_main_arc = 0.50 <= dist <= 0.63 and (-2.55 <= ang <= 0.35) and ny < 0.36
            if in_main_arc:
                if ang < -0.55:
                    r, g, b = 104, 197, 168  # Seafoam teal
                else:
                    r, g, b = 230, 172, 86   # Warm amber accent
            elif in_arc:
                r, g, b = 55, 76, 86

            # Stylized Shinkansen bullet nose silhouette inside center
            in_nose = (
                -0.30 <= ny <= 0.28
                and abs(nx) <= (0.34 - max(0.0, (0.04 - ny) * 0.68))
                and (ny < 0.16 or abs(nx) <= 0.30)
            )
            if in_nose:
                r, g, b = 228, 240, 238
                # Blue Shinkansen belt stripe
                if 0.04 <= ny <= 0.13:
                    r, g, b = 48, 128, 206
                # Cab windshield visor
                if -0.16 <= ny <= -0.04 and abs(nx) <= (0.19 - max(0.0, (-0.04 - ny) * 0.5)):
                    r, g, b = 24, 34, 48
                # Dual headlights
                if 0.17 <= ny <= 0.23 and (abs(nx - 0.14) <= 0.045 or abs(nx + 0.14) <= 0.045):
                    r, g, b = 255, 224, 120

            buf[idx] = r
            buf[idx + 1] = g
            buf[idx + 2] = b
            buf[idx + 3] = alpha

    return bytes(buf)


def encode_png(size: int, rgba: bytes) -> bytes:
    """Encode N x N RGBA buffer into PNG bytes using pure stdlib zlib."""
    raw_rows = bytearray()
    stride = size * 4
    for y in range(size):
        raw_rows.append(0)
        raw_rows.extend(rgba[y * stride : (y + 1) * stride])
    ihdr = struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0)
    idat = zlib.compress(bytes(raw_rows), 6)
    return b"\x89PNG\r\n\x1a\n" + _png_chunk(b"IHDR", ihdr) + _png_chunk(b"IDAT", idat) + _png_chunk(b"IEND", b"")


def write_ico(out_path: Path, png_64: bytes) -> None:
    """Write a single-image PNG-compressed Windows .ico file."""
    header = struct.pack("<HHH", 0, 1, 1)
    entry = struct.pack("<BBBBHHII", 64, 64, 0, 0, 1, 32, len(png_64), 22)
    out_path.write_bytes(header + entry + png_64)


def build_macos_icns(out_icns: Path) -> bool:
    """Build macOS .icns bundle via sips + iconutil from generated master PNG."""
    out_icns.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)
        iconset = tmp_path / "AppIcon.iconset"
        iconset.mkdir()
        master_png = tmp_path / "master_1024.png"
        # Render crisp 512x512 master and upscale cleanly for 1024x1024 so startup is instant
        master_512 = tmp_path / "master_512.png"
        master_512.write_bytes(encode_png(512, render_studio_icon_rgba(512)))
        subprocess.run(
            ["sips", "-z", "1024", "1024", str(master_512), "--out", str(master_png)],
            capture_output=True,
            check=False,
        )
        src_master = master_png if master_png.is_file() else master_512
        sizes = (
            ("icon_16x16.png", 16),
            ("icon_16x16@2x.png", 32),
            ("icon_32x32.png", 32),
            ("icon_32x32@2x.png", 64),
            ("icon_128x128.png", 128),
            ("icon_128x128@2x.png", 256),
            ("icon_256x256.png", 256),
            ("icon_256x256@2x.png", 512),
            ("icon_512x512.png", 512),
            ("icon_512x512@2x.png", 1024),
        )
        for fname, px in sizes:
            subprocess.run(
                ["sips", "-z", str(px), str(px), str(src_master), "--out", str(iconset / fname)],
                capture_output=True,
                check=False,
            )
        res = subprocess.run(["iconutil", "-c", "icns", str(iconset), "-o", str(out_icns)], check=False)
        return res.returncode == 0 and out_icns.is_file()


def main() -> int:
    ap = argparse.ArgumentParser(description="Generate Taito Cab Studio icon files")
    ap.add_argument("--png", type=Path, help="Output PNG path (256x256)")
    ap.add_argument("--ico", type=Path, help="Output Windows ICO path")
    ap.add_argument("--icns", type=Path, help="Output macOS ICNS path")
    args = ap.parse_args()

    if args.png:
        args.png.parent.mkdir(parents=True, exist_ok=True)
        args.png.write_bytes(encode_png(256, render_studio_icon_rgba(256)))
    if args.ico:
        args.ico.parent.mkdir(parents=True, exist_ok=True)
        write_ico(args.ico, encode_png(64, render_studio_icon_rgba(64)))
    if args.icns:
        if not build_macos_icns(args.icns):
            return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
