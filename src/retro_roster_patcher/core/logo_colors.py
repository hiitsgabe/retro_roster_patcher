"""A club's two colours read off its logo, for leagues that send none."""

from __future__ import annotations

import colorsys
import io
from collections import Counter

RGB = tuple[int, int, int]
#: Colours closer than this (per channel) count as one.
MERGE = 40


def _hex(rgb: RGB) -> str:
    return "".join(f"{c:02X}" for c in rgb)


def _neutral(rgb: RGB) -> bool:
    _, lightness, saturation = colorsys.rgb_to_hls(*(c / 255 for c in rgb))
    return saturation < 0.2 or lightness < 0.12 or lightness > 0.92


def colors(png: bytes | None, fallback: tuple[str, str] = ("808080", "FFFFFF")) -> tuple[str, str]:
    """The logo's two most common opaque colours as hex: a colour before
    white, black or grey when the logo has one. `fallback` without Pillow, a
    picture, or anything opaque in it."""
    if not png:
        return fallback
    try:
        from PIL import Image

        image = Image.open(io.BytesIO(png)).convert("RGBA")
    except Exception:
        return fallback
    image.thumbnail((96, 96))
    data = image.tobytes()
    pixels = [
        (data[i], data[i + 1], data[i + 2]) for i in range(0, len(data), 4) if data[i + 3] >= 128
    ]
    if not pixels:
        return fallback
    strip = Image.new("RGB", (len(pixels), 1))
    strip.putdata(pixels)
    quantised = strip.quantize(colors=6, method=Image.Quantize.MEDIANCUT)
    palette = quantised.getpalette() or []
    counts = Counter(quantised.tobytes())
    found: list[RGB] = []
    for index, _ in counts.most_common():
        rgb = (palette[3 * index], palette[3 * index + 1], palette[3 * index + 2])
        if all(max(abs(a - b) for a, b in zip(rgb, seen, strict=True)) > MERGE for seen in found):
            found.append(rgb)
    found.sort(key=_neutral)
    main = found[0]
    other = found[1] if len(found) > 1 else (255, 255, 255)
    return _hex(main), _hex(other)
