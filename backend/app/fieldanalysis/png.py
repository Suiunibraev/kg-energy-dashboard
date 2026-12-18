"""Minimal RGBA PNG encoder (zlib only), for small clipped index layers."""

from __future__ import annotations

import base64
import struct
import zlib

import numpy as np


def encode_rgba(rgba: np.ndarray) -> bytes:
    if rgba.dtype != np.uint8 or rgba.ndim != 3 or rgba.shape[2] != 4:
        raise ValueError("expected HxWx4 uint8")
    h, w, _ = rgba.shape
    raw = b"".join(b"\x00" + rgba[y].tobytes() for y in range(h))

    def chunk(tag: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw, 6)) + chunk(b"IEND", b""))


def data_url(png: bytes) -> str:
    return "data:image/png;base64," + base64.b64encode(png).decode("ascii")


# Fixed comparison scales so colours mean the same thing on every date.
SCALES = {"NDVI": (-0.2, 1.0), "NDMI": (-0.6, 0.6)}
# 5-stop ramps (brown -> green for NDVI; tan -> blue for NDMI)
RAMPS = {
    "NDVI": [(140, 81, 10), (216, 179, 101), (246, 232, 195), (90, 174, 97), (27, 120, 55)],
    "NDMI": [(166, 97, 26), (223, 194, 125), (245, 245, 245), (128, 205, 193), (1, 133, 113)],
}


def colorize(values: np.ndarray, valid: np.ndarray, index: str) -> np.ndarray:
    lo, hi = SCALES[index]
    stops = np.array(RAMPS[index], dtype=np.float64)
    t = np.clip((np.nan_to_num(values, nan=lo) - lo) / (hi - lo), 0, 1) * (len(stops) - 1)
    i0 = np.floor(t).astype(int)
    i1 = np.minimum(i0 + 1, len(stops) - 1)
    frac = (t - i0)[..., None]
    rgb = stops[i0] * (1 - frac) + stops[i1] * frac
    out = np.zeros(values.shape + (4,), dtype=np.uint8)
    out[..., :3] = np.round(rgb).astype(np.uint8)
    out[..., 3] = np.where(valid, 255, 0).astype(np.uint8)  # invalid pixels transparent
    return out
