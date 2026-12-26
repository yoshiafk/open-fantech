"""Generate multi-size Windows .ico and .png OpenFantech icons (Washi & Moss emblem)."""

from __future__ import annotations

import math
import struct
import zlib
from pathlib import Path


def _encode_png(width: int, height: int, rgba: bytearray) -> bytes:
    def chunk(tag: bytes, data: bytes) -> bytes:
        crc = zlib.crc32(tag + data) & 0xFFFFFFFF
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", crc)

    raw = bytearray()
    stride = width * 4
    for y in range(height):
        raw.append(0)
        raw.extend(rgba[y * stride : (y + 1) * stride])

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", ihdr)
        + chunk(b"IDAT", zlib.compress(bytes(raw), level=9))
        + chunk(b"IEND", b"")
    )


def _blend(dst: list[float], r: float, g: float, b: float, a: float) -> None:
    if a <= 0.0:
        return
    inv = 1.0 - a
    dst[0] = r * a + dst[0] * inv
    dst[1] = g * a + dst[1] * inv
    dst[2] = b * a + dst[2] * inv
    dst[3] = a + dst[3] * inv


def _sd_rounded_box(px: float, py: float, bx: float, by: float, rad: float) -> float:
    qx = abs(px) - bx + rad
    qy = abs(py) - by + rad
    return math.hypot(max(qx, 0.0), max(qy, 0.0)) + min(max(qx, qy), 0.0) - rad


def _sd_segment(px: float, py: float, ax: float, ay: float, bx: float, by: float) -> float:
    pax, pay = px - ax, py - ay
    bax, bay = bx - ax, by - ay
    denom = bax * bax + bay * bay
    h = max(0.0, min(1.0, (pax * bax + pay * bay) / denom)) if denom else 0.0
    return math.hypot(pax - bax * h, pay - bay * h)


def _render_icon(size: int) -> bytearray:
    """Render the Washi & Moss ceramic emblem: warm ivory squircle, sumi open ring, moss notch."""
    buf = bytearray(size * size * 4)
    aa_scale = max(1.0, size * 0.48)
    for y in range(size):
        ny = ((y + 0.5) / size) * 2.0 - 1.0
        for x in range(size):
            nx = ((x + 0.5) / size) * 2.0 - 1.0
            px = [0.0, 0.0, 0.0, 0.0]

            # Warm ivory washi squircle (#F5F2EB -> #EAE4D8)
            d_bg = _sd_rounded_box(nx, ny, 0.88, 0.88, 0.30)
            aa = max(0.0, min(1.0, 0.5 - d_bg * aa_scale))
            if aa > 0.0:
                grad_t = (ny + 1.0) * 0.5
                _blend(px, 245 - 11 * grad_t, 242 - 14 * grad_t, 235 - 19 * grad_t, aa)

                # Soft ceramic stone border (#CFC8BA)
                d_bezel = abs(d_bg + 0.05) - 0.022
                bezel_a = max(0.0, min(1.0, 0.5 - d_bezel * aa_scale)) * aa
                _blend(px, 207, 200, 186, bezel_a)

                # Sumi-ink open calibration ring (#1C1B18)
                dist = math.hypot(nx, ny)
                ang = math.atan2(ny, nx)
                in_gap = -1.18 < ang < -0.39
                if not in_gap:
                    d_ring = abs(dist - 0.47) - 0.092
                    ring_a = max(0.0, min(1.0, 0.5 - d_ring * aa_scale)) * aa
                    _blend(px, 28, 27, 24, ring_a)

                # Forest Moss calibration notch (#2B594B)
                d_notch = _sd_segment(nx, ny, 0.25, -0.25, 0.42, -0.42) - 0.094
                notch_a = max(0.0, min(1.0, 0.5 - d_notch * aa_scale)) * aa
                _blend(px, 43, 89, 75, notch_a)

                # Quiet center point in Forest Moss (#2B594B)
                d_dot = dist - 0.095
                dot_a = max(0.0, min(1.0, 0.5 - d_dot * aa_scale)) * aa
                _blend(px, 43, 89, 75, dot_a)

            idx = (y * size + x) * 4
            buf[idx] = max(0, min(255, int(round(px[0]))))
            buf[idx + 1] = max(0, min(255, int(round(px[1]))))
            buf[idx + 2] = max(0, min(255, int(round(px[2]))))
            buf[idx + 3] = max(0, min(255, int(round(px[3] * 255.0))))
    return buf


def build_icons(assets_dir: Path) -> tuple[Path, Path]:
    assets_dir.mkdir(parents=True, exist_ok=True)
    sizes = [256, 64, 48, 32, 16]
    png_frames: list[tuple[int, bytes]] = []
    for s in sizes:
        rgba = _render_icon(s)
        png_frames.append((s, _encode_png(s, s, rgba)))

    png_path = assets_dir / "app.png"
    png_path.write_bytes(png_frames[0][1])

    ico_path = assets_dir / "app.ico"
    header = struct.pack("<HHH", 0, 1, len(png_frames))
    offset = 6 + 16 * len(png_frames)
    dir_entries = bytearray()
    blobs = bytearray()
    for s, data in png_frames:
        w_byte = 0 if s >= 256 else s
        h_byte = 0 if s >= 256 else s
        dir_entries.extend(struct.pack("<BBBBHHII", w_byte, h_byte, 0, 0, 1, 32, len(data), offset))
        blobs.extend(data)
        offset += len(data)

    ico_path.write_bytes(header + bytes(dir_entries) + bytes(blobs))
    return ico_path, png_path


if __name__ == "__main__":
    root = Path(__file__).resolve().parent.parent
    ico, png = build_icons(root / "assets")
    print(f"Generated {ico} ({ico.stat().st_size} bytes) and {png} ({png.stat().st_size} bytes)")
