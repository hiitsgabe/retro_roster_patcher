"""Each league's All-Star team, built from the patched clubs."""

from __future__ import annotations

import dataclasses
from collections.abc import Mapping

from ..kgj_mlb_snes.stat_mapper import MIN_IP
from .models import (
    AL_ALL_STARS,
    BATTERS_PER_TEAM,
    NL_ALL_STARS,
    PITCHERS_PER_TEAM,
    POSITION_CODES,
    STARTERS_PER_TEAM,
    WRBatter,
    WRPitcher,
    WRTeamRecord,
    is_al,
)

NAMES = {NL_ALL_STARS: "NL All-Stars", AL_ALL_STARS: "AL All-Stars"}


def _score(player: WRBatter | WRPitcher) -> int:
    return sum(dataclasses.astuple(player.ratings))


def _league(slot: int, batters: list[WRBatter], pitchers: list[WRPitcher]) -> WRTeamRecord | None:
    if not batters and not pitchers:
        return None
    pool = sorted(batters, key=_score, reverse=True)
    lineup: list[WRBatter] = []
    for position in POSITION_CODES:
        if position == "DH":
            continue
        pick = next((b for b in pool if b.position == position), None)
        if pick is not None:
            pool.remove(pick)
            lineup.append(pick)
    if pool:
        lineup.append(dataclasses.replace(pool.pop(0), position="DH"))
    bench = pool[: BATTERS_PER_TEAM - len(lineup)]
    arms = [
        sorted(
            (p for p in pitchers if p.reliever == reliever),
            key=lambda p: (p.innings < MIN_IP, p.era, -_score(p)),
        )
        for reliever in (False, True)
    ]
    starters = arms[0][:STARTERS_PER_TEAM]
    relievers = arms[1][: PITCHERS_PER_TEAM - STARTERS_PER_TEAM]
    team_batters: list[WRBatter | None] = [dataclasses.replace(b) for b in lineup + bench]
    team_pitchers: list[WRPitcher | None] = [
        dataclasses.replace(p, reliever=i >= STARTERS_PER_TEAM)
        for i, p in enumerate(starters + relievers)
    ]
    team_batters += [None] * (BATTERS_PER_TEAM - len(team_batters))
    team_pitchers += [None] * (PITCHERS_PER_TEAM - len(team_pitchers))
    return WRTeamRecord(index=slot, name=NAMES[slot], batters=team_batters, pitchers=team_pitchers)


def build(teams: Mapping[int, WRTeamRecord]) -> tuple[WRTeamRecord | None, WRTeamRecord | None]:
    """(NL, AL): the best patched player at each position, the best bats on the
    bench, the lowest ERAs (over `MIN_IP` innings first) in the rotation and
    the bullpen; None for a league no club was mapped in."""
    batters: dict[bool, list[WRBatter]] = {False: [], True: []}
    pitchers: dict[bool, list[WRPitcher]] = {False: [], True: []}
    for slot, team in teams.items():
        if slot in NAMES:
            continue
        batters[is_al(slot)].extend(b for b in team.batters if b is not None)
        pitchers[is_al(slot)].extend(p for p in team.pitchers if p is not None)
    return (
        _league(NL_ALL_STARS, batters[False], pitchers[False]),
        _league(AL_ALL_STARS, batters[True], pitchers[True]),
    )
