"""Read package data through `importlib.resources`, never through a path.

This is a correctness requirement rather than a style preference. Both consumers
run the library from inside an archive: `console_utilities` ships as a `.pygame`
zip on Batocera, and `retro_toolbox` embeds CPython through `serious_python`. In
a zip, `open("assets/x.ppf")` fails and `importlib.resources` works.
"""

from __future__ import annotations

import atexit
import io
import pathlib
import tempfile
from collections.abc import Callable
from importlib import resources
from typing import TYPE_CHECKING

from .errors import RetroRosterError

if TYPE_CHECKING:
    from PIL import Image

__all__ = [
    "MissingAssetError",
    "centred_crest",
    "crest_png",
    "package_bytes",
    "package_path",
]

# One temporary copy per asset, keyed by `(package, name)`.
_materialised: dict[tuple[str, str], str] = {}


class MissingAssetError(RetroRosterError):
    """A file expected to be package data was not found in the installation."""


def _unlink(path: str) -> None:
    """Delete `path`, tolerating a caller that already deleted it."""
    pathlib.Path(path).unlink(missing_ok=True)


def package_bytes(package: str, name: str) -> bytes:
    """Read one packaged file as bytes.

    `package` is a dotted module path, e.g.
    `retro_roster_patcher.games.we2002.assets`.

    `name` must be a single filename: `importlib.resources` resolves a separator,
    so `"../assets/x.ppf"` would read outside the package.

    An absent file, an absent package or a malformed `name` becomes
    `MissingAssetError`. Everything else propagates unchanged.
    """
    if name in ("", ".", "..") or "/" in name or "\\" in name:
        raise MissingAssetError(f"Not a single filename: {package}:{name}")
    try:
        return (resources.files(package) / name).read_bytes()
    except (FileNotFoundError, ModuleNotFoundError) as exc:
        raise MissingAssetError(f"Missing packaged asset {package}:{name}") from exc


def package_path(package: str, name: str) -> str:
    """Return a filesystem path to a packaged file, materialising it if needed.

    Always a temporary copy, never the packaged file in place, since the package
    may live inside a zip. Memoised per `(package, name)` and unlinked at
    interpreter exit; a copy deleted from underneath is materialised again.

    Treat the returned path as read-only: every caller is handed the same file.
    """
    key = (package, name)
    cached = _materialised.get(key)
    if cached is not None and pathlib.Path(cached).exists():
        return cached

    data = package_bytes(package, name)

    handle = tempfile.NamedTemporaryFile(suffix=f"-{name}", delete=False)
    # Register before the write, so a write that raises still gets cleaned up.
    atexit.register(_unlink, handle.name)
    try:
        handle.write(data)
    finally:
        handle.close()

    _materialised[key] = handle.name
    return handle.name


def crest_png(
    assets_dir: pathlib.Path | None,
    team_id: int | None,
    url: str,
    transport: Callable[[str, dict, float], bytes] | None = None,
) -> bytes | None:
    """A team's crest image: the user's `assets_dir/logos/<team_id>.png` when
    there is one, else `url` downloaded; None when neither can be had. A failed
    download is None too, so one missing crest never fails a patch."""
    if assets_dir is not None and team_id is not None:
        own = pathlib.Path(assets_dir) / "logos" / f"{team_id}.png"
        if own.is_file():
            return own.read_bytes()
    if not url:
        return None
    from ..sports import _http

    try:
        return (transport or _http.default_transport)(url, {}, 15.0)
    except Exception:  # noqa: BLE001 - a missing crest must not fail the patch
        return None


#: The share of a crest picture left clear around the crest.
CREST_MARGIN = 0.06
#: Margins to try, widest last, for a crest whose detail does not fit the room
#: a game gives its picture: the clear ground compresses to almost nothing.
CREST_MARGINS = (CREST_MARGIN, 0.12, 0.18, 0.24)


def centred_crest(
    png: bytes,
    size: tuple[int, int],
    squash: int = 1,
    white: bool = False,
    margin: float = CREST_MARGIN,
) -> Image.Image:
    """`png` (a crest) centred in a `size` picture, keeping its shape as it
    shows: fitted to the picture `squash` times taller, then stored squashed,
    on a white ground when `white`, else a transparent one."""
    from PIL import Image

    width, height = size
    crest = Image.open(io.BytesIO(png)).convert("RGBA")
    box = (round(width * (1 - 2 * margin)), round(height * squash * (1 - 2 * margin)))
    crest.thumbnail(box, Image.Resampling.LANCZOS)
    canvas = Image.new("RGBA", (width, height * squash), (255, 255, 255, 255 if white else 0))
    canvas.alpha_composite(
        crest, ((width - crest.width) // 2, (height * squash - crest.height) // 2)
    )
    return canvas.resize((width, height), Image.Resampling.LANCZOS) if squash > 1 else canvas
