"""Other leagues' clubs laid over a hockey game's NHL slots.

An AHL club takes its NHL parent's slot (`Team.slot_code` arrives set); every
other league's clubs take the first slots no other club holds, league by
league in the order named and by name within one; today's NHL clubs keep the
slots left. Each roster comes back with `team.slot_code` the game's own code
for its slot.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import replace
from typing import Any

from ..sports.hockeytech import LEAGUES, HockeyTechClient
from ..sports.liiga import LiigaClient
from ..sports.models import Team, TeamRoster
from ..sports.npb import NpbClient
from ..sports.shl import ShlClient
from ..sports.statsapi import SPORTS, StatsApiClient
from .concurrency import emit_status
from .errors import CapabilityError

PROVIDERS = (*LEAGUES, "liiga", "shl")
NAMES = {"ahl": "AHL", "ohl": "OHL", "whl": "WHL", "qmjhl": "QMJHL", "echl": "ECHL"}
NAMES |= {"liiga": "Liiga", "shl": "SHL"}
BASEBALL = ("aaa", "aa", "a+", "a", "lmb", "npb")
NAMES |= {"aaa": "Triple-A", "aa": "Double-A", "a+": "High-A", "a": "Single-A"}
NAMES |= {"lmb": "LMB", "npb": "NPB"}
#: The leagues whose clubs are known by name rather than by city: two can
#: share a city (Tappara and Ilves are both Tampere's).
BY_NAME = ("liiga", "shl")


def client(
    name: str, cache_dir: str, on_status: Callable[[str], None] | None = None, transport: Any = None
) -> HockeyTechClient | LiigaClient | ShlClient:
    if name in LEAGUES:
        return HockeyTechClient(name, cache_dir, on_status, transport)
    if name == "liiga":
        return LiigaClient(cache_dir, on_status, transport)
    if name == "shl":
        return ShlClient(cache_dir, on_status, transport)
    raise ValueError(f"No client for league {name!r}")


def baseball_client(
    name: str, cache_dir: str, on_status: Callable[[str], None] | None = None, transport: Any = None
) -> StatsApiClient | NpbClient:
    """A baseball league's client: it answers the ESPN baseball calls a
    patcher makes of a club (`get_baseball_squad`, ...)."""
    if name in SPORTS:
        return StatsApiClient(name, cache_dir, on_status, transport)
    if name == "npb":
        return NpbClient(cache_dir, on_status, transport)
    raise ValueError(f"No client for league {name!r}")


def baseball_clubs(
    names: Sequence[str],
    clients: Mapping[str, Any],
    mlb: Sequence[Team],
    season: int,
    slot_codes: Sequence[str],
    slot_of: Callable[[str], int | None],
    on_status: Callable[[str], None] | None = None,
) -> list[Team]:
    """The leagues `names`' clubs with players in `season` laid over a
    baseball game's slots (`assign`), today's MLB clubs (`mlb`) keeping the
    rest; each with `slot_code` its slot's. A club with no players that
    season takes no slot, and a league left with none says so. Clubs that
    do not fit are left out, the last named league's last by name first."""
    foreign = []
    for name in names:
        source = clients[name]
        clubs = [t for t in source.teams(season) if source.get_baseball_squad(t.id, season)]
        if not clubs:
            emit_status(
                on_status, f"{NAMES[name]} {season}: no clubs with players; MLB keeps their slots"
            )
        foreign += [TeamRoster(team=t) for t in sorted(clubs, key=lambda t: t.name)]
    room = sum(map(bool, slot_codes))
    if len(foreign) > room:
        left_out = ", ".join(r.team.name for r in foreign[room:])
        emit_status(
            on_status,
            f"{len(foreign) - room} clubs do not fit the game's {room} slots and are left out: "
            f"{left_out}",
        )
        foreign = foreign[:room]
    home = [TeamRoster(team=t) for t in mlb]
    return [r.team for r in assign(foreign, home, slot_codes, slot_of)]


def fetch(
    names: Sequence[str],
    season: int,
    cache_dir: str,
    on_status: Callable[[str], None] | None = None,
    transport: Any = None,
) -> list[TeamRoster]:
    """Every club of the leagues `names`, each with its squad and its season's
    lines (`extra["leaders"]`, the NHL client's keys). `season` is ESPN's, as
    the NHL fill takes it: the year the season ends in."""
    season -= 1
    rosters = []
    for name in names:
        source = client(name, cache_dir, on_status, transport)
        for team in source.teams(season):
            rosters.append(
                TeamRoster(
                    team=team,
                    players=source.squad(team, season),
                    extra={"leaders": source.leaders(team, season)},
                )
            )
    return rosters


def _with_slot(roster: TeamRoster, code: str) -> TeamRoster:
    return replace(roster, team=replace(roster.team, slot_code=code))


def assign(
    foreign: Sequence[TeamRoster],
    nhl: Sequence[TeamRoster],
    slot_codes: Sequence[str],
    slot_of: Callable[[str], int | None],
) -> list[TeamRoster]:
    taken: dict[int, TeamRoster] = {}
    waiting = []
    for roster in foreign:
        slot = slot_of(roster.team.slot_code) if roster.team.slot_code else None
        if slot is None or slot in taken:
            waiting.append(roster)
        else:
            taken[slot] = roster
    leagues = list(dict.fromkeys(r.team.league for r in waiting))
    waiting.sort(key=lambda r: (leagues.index(r.team.league), r.team.name))
    # A slot with no code (an All-Star team) takes no club.
    free = (slot for slot, code in enumerate(slot_codes) if code and slot not in taken)
    left_out = []
    for roster in waiting:
        slot = next(free, None)
        if slot is None:
            left_out.append(roster.team.name)
        else:
            taken[slot] = roster
    if left_out:
        raise CapabilityError(
            f"{len(left_out)} clubs do not fit the game's {sum(map(bool, slot_codes))} slots: "
            f"{', '.join(left_out)}. Name fewer leagues."
        )
    out = {slot: _with_slot(r, slot_codes[slot]) for slot, r in taken.items()}
    for roster in nhl:
        slot = slot_of(roster.team.code)
        if slot is not None and slot not in out:
            out[slot] = _with_slot(roster, slot_codes[slot])
    return [out[slot] for slot in sorted(out)]
