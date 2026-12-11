"""EA's LOC string files (`.loc`), as MVP Baseball (PSP) keeps its text.

`LOCH`, its length (0x14) and three u32s, then chunks, each a tag and its
length (tag included): `LOCI`, which numbers the strings for the code, and
`LOCL`, the strings themselves: a u32 0, their count, one u32 offset each
(from the chunk's start), then the strings, UTF-16LE and NUL-terminated.
"""

from __future__ import annotations

import struct
from collections.abc import Mapping

from ..core.errors import RomError


class LocError(RomError):
    """The bytes are not a LOC file this module can read."""


def _locl(data: bytes) -> tuple[int, int, int]:
    """(offset, length, string count) of the `LOCL` chunk."""
    if len(data) < 8 or data[:4] != b"LOCH":
        raise LocError("Not a LOC file")
    pos = struct.unpack_from("<I", data, 4)[0]
    while pos + 16 <= len(data):
        tag, size = data[pos : pos + 4], struct.unpack_from("<I", data, pos + 4)[0]
        if size < 8 or pos + size > len(data):
            break
        if tag == b"LOCL":
            count = struct.unpack_from("<I", data, pos + 12)[0]
            if 16 + 4 * count > size:
                break
            return pos, size, count
        pos += size
    raise LocError("LOC file has no readable LOCL chunk")


def strings(data: bytes) -> list[str]:
    """Every string, in the order the code numbers them.

    Raises:
        LocError: not a LOC file, or no `LOCL` chunk inside it.
    """
    at, size, count = _locl(data)
    out = []
    for offset in struct.unpack_from(f"<{count}I", data, at + 16):
        start = end = at + offset
        while end + 1 < at + size and data[end : end + 2] != b"\0\0":
            end += 2
        out.append(data[start:end].decode("utf-16-le", errors="replace"))
    return out


def replace(data: bytes, texts: Mapping[int, str]) -> bytes | None:
    """`data` with string `i` reading `texts[i]`, the same length: identical
    strings share one copy, so a longer one finds room. None when the new
    strings do not fit the chunk.

    Raises:
        LocError: not a LOC file, or no `LOCL` chunk inside it.
    """
    old = strings(data)
    new = [texts.get(i, text) for i, text in enumerate(old)]
    if new == old:
        return data
    at, size, count = _locl(data)
    body = bytearray()
    placed: dict[str, int] = {}
    offsets = []
    for text in new:
        if text not in placed:
            placed[text] = 16 + 4 * count + len(body)
            body += text.encode("utf-16-le") + b"\0\0"
        offsets.append(placed[text])
    if 16 + 4 * count + len(body) > size:
        return None
    chunk = data[at : at + 16] + struct.pack(f"<{count}I", *offsets) + body
    return data[:at] + chunk.ljust(size, b"\0") + data[at + size :]
