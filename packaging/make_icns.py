"""Generate a valid Apple .icns icon from a PNG image using stdlib only."""

from __future__ import annotations

import struct
import sys
from pathlib import Path


def build_icns(png_path: Path, out_icns: Path) -> Path:
    """Wrap PNG bytes inside an Apple ICNS container (ic08/ic09 modern PNG chunks)."""
    png_bytes = png_path.read_bytes()
    if not png_bytes.startswith(b"\x89PNG\r\n\x1a\n"):
        raise ValueError(f"Not a PNG file: {png_path}")
    # Read width from PNG IHDR chunk (bytes 16..20)
    width = struct.unpack(">I", png_bytes[16:20])[0]
    if width >= 1024:
        chunk_type = b"ic10"
    elif width >= 512:
        chunk_type = b"ic09"
    elif width >= 256:
        chunk_type = b"ic08"
    else:
        chunk_type = b"ic07"

    chunk_len = 8 + len(png_bytes)
    total_len = 8 + chunk_len
    icns_data = b"icns" + struct.pack(">I", total_len) + chunk_type + struct.pack(">I", chunk_len) + png_bytes
    out_icns.parent.mkdir(parents=True, exist_ok=True)
    out_icns.write_bytes(icns_data)
    return out_icns


if __name__ == "__main__":
    if len(sys.argv) != 3:
        print("Usage: make_icns.py <input.png> <output.icns>", file=sys.stderr)
        raise SystemExit(2)
    out = build_icns(Path(sys.argv[1]), Path(sys.argv[2]))
    print(f"Built {out} ({out.stat().st_size} bytes)")
