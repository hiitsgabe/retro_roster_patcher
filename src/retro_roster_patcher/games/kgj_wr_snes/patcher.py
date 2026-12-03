"""Ken Griffey Jr.'s Winning Run (SNES) on the unified Patcher interface.

Teams map to ROM slots by abbreviation. The 28 clubs keep the slots Rare gave
them in 1996 (Houston and Milwaukee in their old leagues), Tampa Bay and
Arizona take the two expansion slots behind the All-Stars, and the All-Star
teams themselves are rebuilt from the patched clubs.
"""

from __future__ import annotations

import itertools
from pathlib import Path
from typing import Any

from ...core.concurrency import parallel_map
from ...core.errors import ApiError, RomError
from ...core.kits import _hex_colour
from ...core.models import (
    MappedRosters,
    PartialFn,
    PatchResult,
    ProgressFn,
    RomInfo,
    RomSlot,
    SlotMapping,
    StatusFn,
)
from ...core.patcher import Patcher
from ...core.registry import register
from ...sports import _http
from ...sports.espn import EspnClient, _baseball_splits
from ...sports.models import League, LeagueData, Player, Team, TeamRoster
from ..kgj_mlb_snes.identity import CITY, clean
from ..kgj_mlb_snes.patcher import _lineup_positions, _stats
from . import allstars, identity
from .models import (
    ANALYZED_SLOTS,
    BATTERS_PER_TEAM,
    PITCHERS_PER_TEAM,
    STARTERS_PER_TEAM,
    WR_TEAM_ORDER,
    WRBatter,
    WRPitcher,
    WRTeamRecord,
    is_al,
)
from .rom_reader import WRRomReader
from .rom_writer import WRRomWriter
from .stat_mapper import WRStatMapper, _stat

#: The positions a lineup fields, one each: nine with the DH in the AL, eight
#: without in the NL, where the pitcher bats.
LINEUP_POSITIONS = ("C", "1B", "2B", "3B", "SS", "LF", "CF", "RF", "DH")
#: The slots `patch` writes from a mapped club; the All-Stars are built, not mapped.
_PATCHABLE = frozenset(ANALYZED_SLOTS)


def _lineup(slot: int) -> tuple[str, ...]:
    return LINEUP_POSITIONS if is_al(slot) else LINEUP_POSITIONS[:-1]


def _stamp(record: WRTeamRecord, team: Team) -> None:
    nickname = clean(team.short_name or team.name)
    city = CITY.get(team.code.upper()) or clean(clean(team.name).removesuffix(nickname))
    record.city, record.nickname = city or nickname, nickname
    record.code = clean(team.code)
    record.colors = tuple(c for c in map(_hex_colour, (team.color, team.alternate_color)) if c)
    record.team_id, record.logo_url = team.id, team.logo_url


@register("kgj-wr-snes", platform="snes", sport="baseball", providers=("espn",))
class KGJWRPatcher(Patcher):
    """30 patchable slots: the 28 clubs of 1996 in Rare's order, then the Devil
    Rays (30) and Diamondbacks (31). Slots 28 and 29 are the All-Star teams."""

    supports_looks: bool = True

    def __init__(
        self,
        cache_dir: Path | str,
        *,
        provider: str | None = None,
        on_status: StatusFn | None = None,
        on_partial: PartialFn | None = None,
        assets_dir: Path | str | None = None,
        transport: _http.Transport | None = None,
    ) -> None:
        super().__init__(cache_dir, provider=provider, on_status=on_status, on_partial=on_partial)
        self.assets_dir = Path(assets_dir) if assets_dir is not None else None
        self._transport = transport
        self.mapper = WRStatMapper()
        self.api = EspnClient(str(self.cache_dir), on_status, transport=transport)

    def analyze_rom(self, rom_path: Path) -> RomInfo:
        reader = WRRomReader(str(rom_path))
        if not reader.load():
            raise RomError(f"Cannot read ROM: {rom_path}")
        info = reader.get_info()
        return RomInfo(
            path=info.path,
            size=info.size,
            game_id=self.game_id,
            is_valid=info.is_valid,
            slots=[
                RomSlot(
                    index=slot,
                    current_name=f"First player: {first}",
                    display_name=WR_TEAM_ORDER[slot],
                )
                for slot, first in zip(ANALYZED_SLOTS, info.first_players, strict=False)
            ],
            extra={"has_header": info.has_header, "grown": info.grown},
        )

    def fetch(
        self,
        *,
        season: int,
        league_id: int | None = None,
        on_progress: ProgressFn | None = None,
    ) -> LeagueData:
        self.status("Fetching MLB teams...")
        teams = self.api.get_mlb_teams()
        if not teams:
            raise ApiError("The provider returned no MLB teams")
        mapped = [(t, s) for t in teams if (s := self.mapper.get_team_slot(t.code)) is not None]
        if not mapped:
            raise ApiError("No fetched team matches a Winning Run ROM slot")
        is_pitcher = self.mapper.select.is_pitcher
        rosters: list[TeamRoster] = []
        for i, (team, slot) in enumerate(mapped):
            if on_progress is not None:
                on_progress(i / len(mapped), f"Fetching {team.name}...")
            players = self.api.get_baseball_squad(team.id, season) or []
            lines = parallel_map(
                lambda p: self.api.get_baseball_athlete_stats(p.id, season), players
            )
            batters = [p for p in players if not is_pitcher(p)]
            splits = parallel_map(lambda p: self.api.get_baseball_splits(p.id, season), batters)
            rosters.append(
                TeamRoster(
                    team=team,
                    players=players,
                    extra={
                        "stats": {
                            str(p.id): line[kind]
                            for p, line in zip(players, lines, strict=True)
                            if (kind := "pitching" if is_pitcher(p) else "batting") in line
                        },
                        "fielding": {
                            str(p.id): line["fielding"]
                            for p, line in zip(players, lines, strict=True)
                            if not is_pitcher(p) and "fielding" in line
                        },
                        "splits": {
                            str(p.id): _baseball_splits(split)
                            for p, split in zip(batters, splits, strict=True)
                            if split
                        },
                        "lineup": self.api.get_baseball_lineup(team.id, season),
                        "lineup_size": len(_lineup(slot)),
                    },
                )
            )
        if on_progress is not None:
            on_progress(1.0, "Complete")
        return LeagueData(
            league=League(
                id=0,
                name="MLB",
                country="USA",
                country_code="US",
                season=season,
                teams_count=len(rosters),
            ),
            teams=rosters,
        )

    def suggest_squad_order(self, team_roster: TeamRoster) -> list[Player]:
        batters, starters, relievers = self._groups(team_roster)
        return self._append_unused(batters + starters + relievers, team_roster.players)

    def _groups(self, roster: TeamRoster) -> tuple[list[Player], list[Player], list[Player]]:
        slot = self.mapper.get_team_slot(roster.team.code)
        return self.mapper.select.select_roster_groups(
            roster.players,
            _stats(roster),
            roster.extra.get("lineup") or [],
            len(_lineup(slot)) if slot is not None else len(LINEUP_POSITIONS),
        )

    def map_rosters(
        self,
        data: LeagueData,
        slot_mapping: list[SlotMapping] | None = None,
        *,
        order_as_given: bool = False,
    ) -> MappedRosters:
        """One `WRTeamRecord` per matched slot: 15 batters (the lineup first,
        fielding each position once) and 10 pitchers (the rotation first). A
        short squad is topped up from its other group, then repeats players
        rather than leave a 1996 record beside the new ones."""
        self.check_slot_mapping(slot_mapping)
        is_pitcher = self.mapper.select.is_pitcher
        league = self.mapper.league(
            (
                p,
                _stats(r).get(str(p.id), {}),
                (r.extra.get("fielding") or {}).get(str(p.id), {}),
                (r.extra.get("splits") or {}).get(str(p.id), {}),
            )
            for r in data.teams
            for p in r.players
        )
        teams: dict[int, WRTeamRecord] = {}
        for roster in data.teams:
            slot = self.mapper.get_team_slot(roster.team.code)
            if slot is None or slot not in _PATCHABLE or not roster.players:
                continue
            stats, fielding = _stats(roster), roster.extra.get("fielding") or {}
            splits = roster.extra.get("splits") or {}
            if order_as_given:
                batters = self._given_blocks(
                    roster.players, [(lambda p: not is_pitcher(p), BATTERS_PER_TEAM)]
                )
                pitchers = self._given_blocks(roster.players, [(is_pitcher, PITCHERS_PER_TEAM)])
            else:
                batters, starters, relievers = self._groups(roster)
                pitchers = starters + relievers
            rest = self._append_unused(batters + pitchers, roster.players)[
                len(batters) + len(pitchers) :
            ]
            short = BATTERS_PER_TEAM - len(batters)
            batters = batters + rest[:short]
            pitchers = (pitchers + rest[short:])[:PITCHERS_PER_TEAM]
            again = itertools.cycle(roster.players)
            batters += [next(again) for _ in range(BATTERS_PER_TEAM - len(batters))]
            pitchers += [next(again) for _ in range(PITCHERS_PER_TEAM - len(pitchers))]

            hitters: list[WRBatter | None] = [
                self.mapper.map_batter(
                    p,
                    stats.get(str(p.id), {}),
                    fielding.get(str(p.id), {}),
                    splits.get(str(p.id), {}),
                    league,
                )
                for p in batters
            ]
            lineup = [h for h in hitters[: len(_lineup(slot))] if h is not None]
            usage = sorted(
                range(len(lineup)),
                key=lambda i: -(_stat(stats.get(str(batters[i].id), {}), "GS") or 0),
            )
            positions = _lineup_positions([lineup[i].position for i in usage], _lineup(slot))
            for i, position in zip(usage, positions, strict=True):
                lineup[i].position = position
            arms: list[WRPitcher | None] = [
                self.mapper.map_pitcher(p, stats.get(str(p.id), {}), j < STARTERS_PER_TEAM, league)
                for j, p in enumerate(pitchers)
            ]
            record = WRTeamRecord(
                index=slot, name=WR_TEAM_ORDER[slot], batters=hitters, pitchers=arms
            )
            _stamp(record, roster.team)
            teams[slot] = record
        return MappedRosters(game_id=self.game_id, teams=teams)

    def patch(
        self,
        *,
        rom_path: Path,
        output_path: Path,
        rosters: MappedRosters,
        on_progress: ProgressFn | None = None,
        **options: Any,
    ) -> PatchResult:
        rosters.require_game(self.game_id)
        self.status("Validating ROM...")
        writer = WRRomWriter(
            str(rom_path), str(output_path), looks=bool(options.get("looks", True))
        )
        if not writer.load():
            raise RomError(f"Not a valid Ken Griffey Jr.'s Winning Run ROM: {rom_path}")
        clubs = {slot: team for slot, team in rosters.teams.items() if slot in _PATCHABLE}
        stars = {team.index: team for team in allstars.build(clubs) if team is not None}
        targets = sorted(clubs | stars)
        teams_patched = players_patched = 0
        for index, slot in enumerate(targets):
            team = (clubs | stars)[slot]
            if on_progress is not None:
                on_progress(index / len(targets), f"Writing {team.name}...")
            written = writer.write_team(slot, team)
            teams_patched += written > 0
            players_patched += written
        for note in identity.draw(writer.data, clubs):
            self.status(note)
        if on_progress is not None:
            on_progress(1.0, "Saving patched ROM...")
        writer.update_checksum()
        self.status("Saving patched ROM...")
        if not writer.finalize():
            raise RomError(f"Failed to write patched ROM to {output_path}")
        return PatchResult(
            output_path=str(output_path),
            teams_patched=teams_patched,
            players_patched=players_patched,
        )


__all__ = ["KGJWRPatcher"]
