"""Ken Griffey Jr.'s Winning Run (SNES) on the unified Patcher interface.

Teams map to ROM slots by abbreviation. The 28 clubs keep the slots Rare gave
them in 1996 (Houston and Milwaukee in their old leagues), Tampa Bay and
Arizona take the two expansion slots behind the All-Stars, and the All-Star
teams themselves are rebuilt from the patched clubs.
"""

from __future__ import annotations

import copy
import hashlib
import importlib.util
import io
import itertools
from collections.abc import Collection
from functools import partial
from pathlib import Path
from typing import TYPE_CHECKING, Any

from ...core import league_slots
from ...core.concurrency import parallel_map
from ...core.errors import ApiError, RomError
from ...core.headshots import measure_faces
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
from ...core.skin import tone
from ...formats import snes
from ...sports import _http
from ...sports.espn import EspnClient, _baseball_splits
from ...sports.models import League, LeagueData, Player, Team, TeamRoster
from ..kgj_mlb_snes.identity import CITY, clean
from ..kgj_mlb_snes.patcher import _lineup_positions, _stats
from . import allstars, identity, logos, looks, screens, wordmarks
from .models import (
    ANALYZED_SLOTS,
    BATTERS_PER_TEAM,
    MODERN_MLB_TO_WR,
    PITCHERS_PER_TEAM,
    STARTERS_PER_TEAM,
    WR_TEAM_ORDER,
    WRBatter,
    WRPitcher,
    WRTeamRecord,
    is_al,
)
from .rom_reader import WRRomReader, header_size
from .rom_writer import WRRomWriter
from .stat_mapper import WRStatMapper, _stat

if TYPE_CHECKING:
    from PIL import Image

#: The positions a lineup fields, one each: nine with the DH in the AL, eight
#: without in the NL, where the pitcher bats.
LINEUP_POSITIONS = ("C", "1B", "2B", "3B", "SS", "LF", "CF", "RF", "DH")
#: The slots `patch` writes from a mapped club; the All-Stars are built, not mapped.
_PATCHABLE = frozenset(ANALYZED_SLOTS)


def _call(method: Any, season: int, player: Player) -> Any:
    return method(player.id, season)


def _lineup(slot: int) -> tuple[str, ...]:
    return LINEUP_POSITIONS if is_al(slot) else LINEUP_POSITIONS[:-1]


def _stamp(record: WRTeamRecord, team: Team) -> None:
    record.team_id, record.logo_url = team.id, team.logo_url
    if team.league:
        record.league = team.league
        record.nickname = clean(team.nickname or team.name)
        record.city = clean(team.city) or record.nickname
        record.code = clean(team.code)
        return
    nickname = clean(team.short_name or team.name)
    city = CITY.get(team.code.upper()) or clean(clean(team.name).removesuffix(nickname))
    record.city, record.nickname = city or nickname, nickname
    record.code = clean(team.code)
    record.colors = tuple(c for c in map(_hex_colour, (team.color, team.alternate_color)) if c)
    record.team_id, record.logo_url = team.id, team.logo_url


@register(
    "kgj-wr-snes", platform="snes", sport="baseball", providers=("espn", *league_slots.BASEBALL)
)
class KGJWRPatcher(Patcher):
    """30 patchable slots: the 28 clubs of 1996 in Rare's order, then the Devil
    Rays (30) and Diamondbacks (31). Slots 28 and 29 are the All-Star teams."""

    supports_looks: bool = True
    supports_logos: bool = True
    league_providers = league_slots.BASEBALL
    #: Screen art `patch(images={name: png})` replaces; `export_images` writes it out.
    image_slots: tuple[str, ...] = screens.IMAGE_SLOT_NAMES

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
        #: Each named league's client, built on first use.
        self.league_api: dict[str, Any] = {}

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
        if self.leagues:
            teams = self._with_leagues(teams, season)
        mapped = [(t, s) for t in teams if (s := self._slot(t)) is not None]
        if not mapped:
            raise ApiError("No fetched team matches a Winning Run ROM slot")
        is_pitcher = self.mapper.select.is_pitcher
        rosters: list[TeamRoster] = []
        for i, (team, slot) in enumerate(mapped):
            if on_progress is not None:
                on_progress(i / len(mapped), f"Fetching {team.name}...")
            api = self.league_api[team.league] if team.league else self.api
            players = api.get_baseball_squad(team.id, season) or []
            lines = parallel_map(partial(_call, api.get_baseball_athlete_stats, season), players)
            batters = [p for p in players if not is_pitcher(p)]
            splits = parallel_map(partial(_call, api.get_baseball_splits, season), batters)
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
                        "lineup": api.get_baseball_lineup(team.id, season),
                        "lineup_size": len(_lineup(slot)),
                    },
                )
            )
        if on_progress is not None:
            on_progress(1.0, "Complete")
        return LeagueData(
            league=League(
                id=0,
                name=" + ".join(
                    [*(league_slots.NAMES[n] for n in self.leagues), "MLB"]
                    if self.leagues
                    else ["MLB"]
                ),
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

    def _slot(self, team: Team) -> int | None:
        return self.mapper.get_team_slot(team.slot_code or team.code)

    def _with_leagues(self, mlb: list[Team], season: int) -> list[Team]:
        """The named leagues' clubs laid over the club slots (never the
        All-Stars'), today's MLB clubs keeping the rest."""
        for name in self.leagues:
            if name not in self.league_api:
                self.league_api[name] = league_slots.baseball_client(
                    name, str(self.cache_dir), self.on_status, self._transport
                )
        self.status(f"Fetching {', '.join(league_slots.NAMES[n] for n in self.leagues)} clubs...")
        codes = [
            next((c for c, s in MODERN_MLB_TO_WR.items() if s == slot), "")
            if slot in _PATCHABLE
            else ""
            for slot in range(max(_PATCHABLE) + 1)
        ]
        return league_slots.baseball_clubs(
            self.leagues,
            self.league_api,
            mlb,
            season,
            codes,
            self.mapper.get_team_slot,
            self.on_status,
        )

    def _groups(self, roster: TeamRoster) -> tuple[list[Player], list[Player], list[Player]]:
        slot = self._slot(roster.team)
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
            slot = self._slot(roster.team)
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
            looks.dress(record, {})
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
        dress = bool(options.get("looks", True))
        writer = WRRomWriter(str(rom_path), str(output_path), looks=dress)
        if not writer.load():
            raise RomError(f"Not a valid Ken Griffey Jr.'s Winning Run ROM: {rom_path}")
        if dress:
            rosters = self._skin_tones(rosters)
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
        pictures = self._logos(rosters) if options.get("logos", True) else {}
        self._note_bare_logos(rosters, set(pictures))
        screen_art = screens.load_images(options.get("images"), self.status)
        start = header_size(len(writer.data))
        body = bytearray(writer.data[start:])
        snes.grow_exhirom(body)
        if importlib.util.find_spec("PIL") is None:
            self.status("Pillow is not installed; wordmarks skipped")
        else:
            self.status("Drawing wordmarks...")
            wordmarks.write_wordmarks(body, clubs)
        if pictures:
            self.status("Drawing logos...")
            logos.write_logos(body, pictures)
        for note in screens.write(body, screen_art):
            self.status(note)
        writer.data[start:] = body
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

    def export_images(self, rom_path: Path, out_dir: Path) -> list[Path]:
        """Write each slot's current art as `<out_dir>/<slot>.png`, to edit and feed back."""
        if not Path(rom_path).exists():
            raise RomError(f"ROM not found: {rom_path}")
        return screens.export(Path(rom_path), Path(out_dir))

    def _note_bare_logos(self, rosters: MappedRosters, drawn: Collection[int]) -> None:
        """Name every other league's club whose own logo was not drawn: it
        shows its slot's MLB club's."""
        bare = [
            f"{record.city} {record.nickname}"
            for slot, record in rosters.teams.items()
            if record.league and slot not in drawn
        ]
        if bare:
            self.status(f"No logo drawn for {', '.join(bare)}: they show their slot's MLB logo")

    def _logos(self, rosters: MappedRosters) -> dict[int, Image.Image]:
        """Each mapped coin slot's logo: `assets_dir/logos/<team_id>.png`, else
        the provider's (downloaded once into `cache_dir/logos`). A slot with
        neither, or one that will not load, keeps the cartridge's art; without
        Pillow every slot does, with one status line."""
        sources = {}
        for slot, record in rosters.teams.items():
            if slot >= logos.TEAMS:
                continue
            override = (
                self.assets_dir / "logos" / f"{record.team_id}.png"
                if self.assets_dir is not None
                else None
            )
            if override is not None and not override.is_file():
                override = None
            if override is not None or record.logo_url:
                sources[slot] = (record, override)
        if not sources:
            return {}
        try:
            from PIL import Image
        except ImportError:
            self.status("Pillow is not installed; team logos skipped")
            return {}
        pictures: dict[int, Image.Image] = {}
        for slot, (record, override) in sources.items():
            self.status(f"Fetching {record.name or record.code} logo...")
            try:
                png = override.read_bytes() if override else self._load_logo(record.logo_url)
                picture = Image.open(io.BytesIO(png))
                picture.load()
            except Exception as exc:  # noqa: BLE001 - a bad download or an unreadable image
                self.status(f"{record.name}: logo skipped: {exc}")
                continue
            pictures[slot] = picture
        return pictures

    def _load_logo(self, url: str) -> bytes:
        """The logo bytes, from `cache_dir/logos` or downloaded once."""
        cache = self.cache_dir / "logos" / f"{hashlib.sha1(url.encode()).hexdigest()}.png"
        if cache.is_file():
            return cache.read_bytes()
        tx = self._transport or _http.default_transport
        try:
            content = tx(url, {}, 15.0)
        except Exception as exc:
            raise ApiError(f"GET {url} failed: {exc}") from exc
        cache.parent.mkdir(parents=True, exist_ok=True)
        cache.write_bytes(content)
        return content

    def _skin_tones(self, rosters: MappedRosters) -> MappedRosters:
        """`rosters` with each player whose head shot shows a face dressed for
        its complexion, as a copy; without faces the mapped looks stand."""
        urls = {
            record.player_id: record.photo_url
            for team in rosters.teams.values()
            for record in (*team.batters, *team.pitchers)
            if record is not None and record.photo_url
        }
        faces = measure_faces(self.cache_dir, urls, self._transport, self.status)
        tones = {
            pid: tone(face.ita, looks.SKIN_CUTS)
            for pid, face in faces.items()
            if face.ita is not None
        }
        if not tones:
            return rosters
        dressed = copy.deepcopy(rosters)
        for team in dressed.teams.values():
            looks.dress(team, tones)
        return dressed


__all__ = ["KGJWRPatcher"]
