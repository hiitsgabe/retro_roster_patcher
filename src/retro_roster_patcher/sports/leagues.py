"""What the other hockey leagues' clients share: a cached GET, and the leader
keys the NHL client uses (`NhlApiClient.get_hockey_team_leaders`), so a
patcher reads every league's stats the same way.

These sources are the leagues' own sites' internal endpoints, with no
published contract: every response is cached, and a payload without the keys
a client reads raises `ApiError` naming the URL.
"""

from __future__ import annotations

import hashlib
import json
import os
from collections.abc import Callable, Mapping
from typing import Any

from ..core.concurrency import emit_status
from ..core.errors import ApiError, ensure_cache_dir
from . import _http
from .models import Player


def skater_line(
    gp: Any, g: Any, a: Any, plus_minus: Any, pim: Any, shots: Any = None, toi: Any = None
) -> dict[str, Any]:
    """The NHL client's skater keys; `toi` is seconds a game, or "mm:ss"."""
    goals, assists = _int(g), _int(a)
    line: dict[str, Any] = {
        "GP": _int(gp),
        "G": goals,
        "A": assists,
        "PTS": goals + assists,
        "+/-": _int(plus_minus),
        "PIM": _int(pim),
    }
    if shots is not None:
        line["S"] = _int(shots)
    if toi is not None:
        minutes, _, seconds = str(toi).partition(":")
        line["TOI"] = _int(minutes) * 60 + _int(seconds) if seconds else _float(toi)
    return line


def goalie_line(
    gp: Any,
    w: Any,
    losses: Any,
    gaa: Any,
    sv: Any,
    so: Any = 0,
    saves: Any = None,
    against: Any = None,
) -> dict[str, Any]:
    save = _float(sv)
    line: dict[str, Any] = {
        "GP": _int(gp),
        "W": _int(w),
        "L": _int(losses),
        "GAA": _float(gaa),
        # Some leagues send 90.1, the NHL client 0.901.
        "SV%": save / 100 if save > 1 else save,
        "SO": _int(so),
    }
    if saves is not None:
        line["SV"] = _int(saves)
    if against is not None:
        line["GA"] = _int(against)
    return line


def _int(value: Any) -> int:
    try:
        return int(float(str(value).strip() or 0))
    except ValueError:
        return 0


def _float(value: Any) -> float:
    try:
        return float(str(value).strip().replace(",", ".") or 0)
    except ValueError:
        return 0.0


def inches(feet_inches: str) -> float:
    """`6-3` -> 75."""
    feet, _, rest = str(feet_inches or "").partition("-")
    return float(_int(feet) * 12 + _int(rest)) if feet.strip().isdigit() else 0.0


def split_forwards(players: list[Player], assists: Mapping[int, float]) -> None:
    """Give each forward filed only as a forward ("F") a line position: the
    ones with the most `assists` a game centre, until a third of the forwards
    are centres, and the rest the wing their hand suits."""
    forwards = [p for p in players if p.position not in ("D", "G")]
    loose = sorted((p for p in forwards if p.position == "F"), key=lambda p: -assists.get(p.id, 0))
    wanted = round(len(forwards) / 3) - sum(p.position == "C" for p in forwards)
    for k, player in enumerate(loose):
        if k < wanted:
            player.position = "C"
        else:
            player.position = {"L": "LW", "R": "RW"}.get(player.handedness, ("LW", "RW")[k % 2])


def need(data: Any, url: str, *keys: str) -> Any:
    """`data[k1][k2]...`, or an `ApiError` naming the URL when the shape changed."""
    for key in keys:
        if not isinstance(data, Mapping) or key not in data:
            raise ApiError(f"Unexpected response from {url}: no {key!r}")
        data = data[key]
    return data


class LeagueClient:
    """A cached JSON GET for one league's client."""

    league = ""

    def __init__(
        self,
        cache_dir: str,
        on_status: Callable[[str], None] | None = None,
        transport: _http.Transport | None = None,
    ) -> None:
        self.cache_dir = cache_dir
        self.on_status = on_status
        self._transport = transport
        ensure_cache_dir(cache_dir)

    def get(self, url: str, *, jsonp: bool = False) -> Any:
        digest = hashlib.sha1(url.encode()).hexdigest()[:16]
        path = os.path.join(self.cache_dir, f"{self.league}_{digest}.json")
        if os.path.exists(path):
            with open(path) as f:
                return json.load(f)
        emit_status(self.on_status, f"Fetching {url}...")
        if jsonp:
            tx = self._transport or _http.default_transport
            try:
                body = tx(url, {}, _http.DEFAULT_TIMEOUT)
            except ApiError:
                raise
            except Exception as exc:
                raise ApiError(f"GET {url} failed: {exc}") from exc
            text = body.decode("utf-8").strip()
            if text.startswith("(") and text.endswith(")"):
                text = text[1:-1]
            try:
                data = json.loads(text)
            except ValueError as exc:
                raise ApiError(f"Malformed JSON from {url}: {exc}") from exc
        else:
            data = _http.get_json(url, transport=self._transport)
        with open(path, "w") as f:
            json.dump(data, f)
        return data

    def text(self, url: str) -> str:
        """A page's text, cached like `get`."""
        digest = hashlib.sha1(url.encode()).hexdigest()[:16]
        path = os.path.join(self.cache_dir, f"{self.league}_{digest}.html")
        if os.path.exists(path):
            with open(path, encoding="utf-8") as f:
                return f.read()
        emit_status(self.on_status, f"Fetching {url}...")
        tx = self._transport or _http.default_transport
        try:
            body = tx(url, {}, _http.DEFAULT_TIMEOUT)
        except ApiError:
            raise
        except Exception as exc:
            raise ApiError(f"GET {url} failed: {exc}") from exc
        page = body.decode("utf-8", errors="replace")
        with open(path, "w", encoding="utf-8") as f:
            f.write(page)
        return page
