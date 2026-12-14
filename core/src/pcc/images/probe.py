# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Görsel baytlarından biçim ve ölçü çıkarımı: dosyayı tam çözmeden (decode) yalnızca başlıklarını okur.

Pillow gibi ağır bir görüntü işleme kütüphanesi eklemeden (paketleme boyutu/bağımlılık riski) PNG, JPEG, GIF,
WebP (VP8X/VP8L/VP8 ) ve SVG için biçim + genişlik × yükseklik çıkarılır. AVIF/ICO gibi daha az yaygın biçimlerde
yalnızca biçim adı döner, ölçü None kalır (sahte "0×0" göstermek yerine).
"""

from __future__ import annotations

import re
import struct
from contextlib import suppress
from dataclasses import dataclass

_SVG_DIM = re.compile(rb'(width|height)\s*=\s*["\']?\s*([\d.]+)')
_SVG_VIEWBOX = re.compile(rb'viewBox\s*=\s*["\']?\s*[\d.+-]+\s+[\d.+-]+\s+([\d.]+)\s+([\d.]+)')


@dataclass(slots=True)
class ImageInfo:
    format: str | None
    width: int | None
    height: int | None


def _png(data: bytes) -> ImageInfo | None:
    if len(data) < 24 or data[:8] != b"\x89PNG\r\n\x1a\n":
        return None
    w, h = struct.unpack(">II", data[16:24])
    return ImageInfo("png", w, h)


def _gif(data: bytes) -> ImageInfo | None:
    if len(data) < 10 or data[:6] not in (b"GIF87a", b"GIF89a"):
        return None
    w, h = struct.unpack("<HH", data[6:10])
    return ImageInfo("gif", w, h)


def _jpeg(data: bytes) -> ImageInfo | None:
    if len(data) < 4 or data[:2] != b"\xff\xd8":
        return None
    i = 2
    n = len(data)
    sof = {0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF}
    while i + 3 < n:
        if data[i] != 0xFF:
            i += 1
            continue
        marker = data[i + 1]
        if marker in (0xD8, 0x01) or 0xD0 <= marker <= 0xD7:
            i += 2
            continue
        if i + 4 > n:
            break
        seg_len = struct.unpack(">H", data[i + 2:i + 4])[0]
        if marker in sof:
            if i + 9 > n:
                break
            h, w = struct.unpack(">HH", data[i + 5:i + 9])
            return ImageInfo("jpeg", w, h)
        if marker == 0xD9 or seg_len < 2:
            break
        i += 2 + seg_len
    return ImageInfo("jpeg", None, None)


def _webp(data: bytes) -> ImageInfo | None:
    if len(data) < 16 or data[:4] != b"RIFF" or data[8:12] != b"WEBP":
        return None
    fourcc = data[12:16]
    if fourcc == b"VP8X" and len(data) >= 30:
        w = int.from_bytes(data[24:27], "little") + 1
        h = int.from_bytes(data[27:30], "little") + 1
        return ImageInfo("webp", w, h)
    if fourcc == b"VP8L" and len(data) >= 25 and data[20] == 0x2F:
        b = data[21:25]
        bits = int.from_bytes(b, "little")
        w = (bits & 0x3FFF) + 1
        h = ((bits >> 14) & 0x3FFF) + 1
        return ImageInfo("webp", w, h)
    if fourcc == b"VP8 " and len(data) >= 30 and data[23:26] == b"\x9d\x01\x2a":
        w, h = struct.unpack("<HH", data[26:30])
        return ImageInfo("webp", w & 0x3FFF, h & 0x3FFF)
    return ImageInfo("webp", None, None)


def _svg(data: bytes) -> ImageInfo | None:
    head = data[:2048].lstrip()
    if not (head.startswith(b"<svg") or b"<svg" in data[:4096]):
        return None
    vb = _SVG_VIEWBOX.search(data[:4096])
    dims: dict[str, float] = {}
    for m in _SVG_DIM.finditer(data[:4096]):
        with suppress(ValueError):
            dims[m.group(1).decode()] = float(m.group(2))
    if "width" in dims and "height" in dims:
        return ImageInfo("svg", int(dims["width"]), int(dims["height"]))
    if vb:
        return ImageInfo("svg", int(float(vb.group(1))), int(float(vb.group(2))))
    return ImageInfo("svg", None, None)


def _bmp(data: bytes) -> ImageInfo | None:
    if len(data) < 26 or data[:2] != b"BM":
        return None
    w, h = struct.unpack("<ii", data[18:26])
    return ImageInfo("bmp", w, abs(h))


def _ico(data: bytes) -> ImageInfo | None:
    if len(data) < 6 or data[:4] != b"\x00\x00\x01\x00":
        return None
    return ImageInfo("ico", None, None)


def _avif(data: bytes) -> ImageInfo | None:
    if len(data) < 12 or data[4:8] != b"ftyp":
        return None
    brand = data[8:12]
    if brand not in (b"avif", b"avis", b"heic", b"heif", b"mif1", b"msf1"):
        return None
    return ImageInfo("avif" if brand.startswith(b"avi") else "heic", None, None)


_SNIFFERS = (_png, _jpeg, _gif, _webp, _bmp, _ico, _avif, _svg)


def probe(data: bytes, content_type: str | None = None) -> ImageInfo:
    """Baytlardan biçim/ölçü çıkarır; hiçbiri eşleşmezse content-type'tan biçim adı, ölçüler None."""
    for sniffer in _SNIFFERS:
        info = sniffer(data)
        if info is not None:
            return info
    fmt = None
    if content_type and "/" in content_type:
        fmt = content_type.split("/", 1)[1].split(";")[0].strip().lower() or None
    return ImageInfo(fmt, None, None)
