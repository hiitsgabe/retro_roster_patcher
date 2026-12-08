"""The one interface every game patcher implements.

Four methods, in the order a wizard calls them:

    analyze_rom  -> is this the right ROM, and what slots does it have?
    fetch        -> pull real-world roster data from a provider
    map_rosters  -> reduce that data to what this game's writer consumes
    patch        -> write the output ROM

`fetch` and `patch` are separate so a caller can preview between them without
re-running the network step.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Callable, Collection
from pathlib import Path
from typing import Any

from ..sports.models import League, LeagueData, Player, Team, TeamRoster
from .concurrency import emit_status
from .errors import CapabilityError
from .kits import KitTemplate
from .models import (
    MappedRosters,
    PartialFn,
    PatchResult,
    ProgressFn,
    RomInfo,
    SlotMapping,
    StatusFn,
)


class Patcher(ABC):
    """Base class for game patchers.

    The five capability attributes below are placeholders overwritten by
    `@register`. They are declared here so type checkers and IDEs see them.
    """

    game_id: str = ""
    platform: str = ""
    sport: str = ""
    requires_slot_mapping: bool = False
    #: How many slots one league fills in slot order (`slot_order` first, then
    #: by index); the app maps only that many teams. None: no limit known.
    team_slots: int | None = None
    providers: tuple[str, ...] = ()
    #: Among `providers`, the other leagues a patch can take its clubs from,
    #: several at once (`provider="liiga,shl"`).
    league_providers: tuple[str, ...] = ()

    #: `patch(kits=...)` is understood. Absent or True draws every mapped
    #: team's kits from its colours (`core.kits.default_kits`); False keeps the
    #: ROM's; a dict `{slot: {"home": KIT, "away": KIT}}` overrides a slot,
    #: where KIT is a `KitSpec`, its dict, `{"image": png bytes or path}` (a
    #: picture of the kit; a game that cannot take a texture derives a
    #: `KitSpec` from it with `kit_from_image`), `{"template": n}` (one of the
    #: game's own jersey designs, see `kit_templates`) or None (the default).
    supports_kits: bool = False
    #: `patch(looks=...)`: True (the default) dresses each player after his
    #: provider head shot (`core.headshots.measure_faces`); False skips the
    #: photos and gives every player one plain default look.
    supports_looks: bool = False
    #: Whether `patch` writes each team's formation into the ROM.
    writes_formation: bool = False
    #: The formations (`"4-4-2"`, ...) the ROM can write, when `writes_formation`.
    formations: tuple[str, ...] = ()
    #: (name, first slot, count) for games whose slots form named groups.
    slot_groups: tuple[tuple[str, int, int], ...] = ()
    #: How many leagues one patch takes, the k-th filling `slot_groups[k]`. 1
    #: unless the game holds each group as a league of its own: groups can
    #: just describe the slots, and a second league would overwrite the next.
    max_leagues: int = 1
    #: National teams are slots `national_slot_base` and up.
    supports_nationals: bool = False
    national_slot_base: int | None = None
    #: `sports.nationals.fetch_top_nations` can fill the slots a league leaves
    #: (`fill_slots`) with today's best-ranked national teams.
    supports_nation_fill: bool = False
    #: `sports.clubs.fetch_top_clubs` can fill the club slots the leagues leave
    #: (`club_fill_slots`) with today's best clubs by UEFA coefficient.
    supports_club_fill: bool = False
    #: `sports.clubs.fetch_libertadores` can put this season's Copa Libertadores clubs in the
    #: game's own Copa clubs (`libertadores_slots`).
    supports_libertadores: bool = False

    def __init__(
        self,
        cache_dir: Path | str,
        *,
        provider: str | None = None,
        on_status: StatusFn | None = None,
        on_partial: PartialFn | None = None,
    ) -> None:
        """Build a patcher.

        `cache_dir` accepts a string as well as a `Path`: callers across the JSON
        boundary can only hand over strings.

        Keep construction free of network I/O, so `retro-roster analyze` can
        instantiate every registered patcher purely to inspect a ROM. It is not
        free of side effects — a sports client creates its cache directory from
        its constructor, so this can raise `StorageError`.
        """
        names = [part.strip() for part in (provider or "").split(",") if part.strip()]
        for name in names:
            if name not in self.providers:
                supported = ", ".join(self.providers) or "none"
                raise CapabilityError(
                    f"{self._subject()} does not support provider {name!r}. Supported: {supported}"
                )
        #: The other leagues whose clubs the patch lays over the game's slots,
        #: today's NHL (`provider`) filling the rest.
        self.leagues = tuple(name for name in names if name in self.league_providers)
        if self.leagues and len(self.leagues) != len(names):
            if self.sport == "baseball":
                raise CapabilityError(
                    "The MLB fill always comes from ESPN; name only the leagues, e.g. aaa,npb"
                )
            raise CapabilityError(
                "The NHL fill always comes from ESPN; name only the leagues, e.g. liiga,shl"
            )
        if self.leagues:
            provider = self.providers[0]
        self.cache_dir = Path(cache_dir)
        self.provider = provider or (self.providers[0] if self.providers else None)
        self.on_status = on_status
        self.on_partial = on_partial

    def _subject(self) -> str:
        """Name this patcher in an error message.

        `game_id` is empty until `@register` stamps it, hence the fallback.
        """
        return self.game_id or type(self).__name__

    def status(self, message: str) -> None:
        """Report a human-readable status message, if anyone is listening."""
        emit_status(self.on_status, message)

    def partial(self, data: Any) -> None:
        """Publish an intermediate result worth showing before the call returns."""
        if self.on_partial is not None:
            self.on_partial(data)

    def check_slot_mapping(self, slot_mapping: list[SlotMapping] | None) -> None:
        """Enforce the declared slot-mapping capability.

        Call this at the top of `map_rosters`. It checks presence against the
        declared capability and nothing else; validating slot indices and
        checking them against the ROM remain the subclass's job.
        """
        if self.requires_slot_mapping:
            if not slot_mapping:
                raise CapabilityError(f"{self._subject()} requires a slot mapping")
        elif slot_mapping:
            raise CapabilityError(
                f"{self._subject()} does not use slot mappings; it maps teams automatically"
            )

    def suggest_squad_order(self, team_roster: TeamRoster) -> list[Player]:
        """Return this team's players in the order this game would field them.

        A UI editor shows the squad in this order — starters first (by the
        game's own position template), then bench, then any extras the ROM will
        not store. It reuses the same selection each game already applies in
        `map_rosters`, then appends whatever that selection dropped, so the list
        is a reordering of the full squad and loses no player.

        The default returns the players untouched; games with a roster model
        override it. By default `map_rosters` still runs its own selection at
        patch time; pass it `order_as_given=True` to write an edited copy of
        this list as it stands.
        """
        return list(team_roster.players)

    def kit_templates(self, rom_path: Path) -> list[KitTemplate]:
        """The game's own jersey designs, for `patch(kits={slot: {"home": {"template": n}}})`.

        None by default; a game whose ROM holds designs a kit can point at
        reads them off `rom_path`.
        """
        return []

    def fill_slots(self, rom_path: Path) -> list[int]:
        """The slots a nation fill may use, in the order it fills them. None by default."""
        return []

    def home_only_slots(self, rom_path: Path) -> list[int]:
        """The `fill_slots` only their own nation may take (`ranked_slot_map`'s
        `home_only`): a moved nation's flag would draw wrong there. None by default."""
        return []

    def fill_regions(self, rom_path: Path) -> dict[int, str]:
        """Each `fill_slots` slot's confederation ("UEFA", "CAF", ...;
        `sports.nationals.CONFEDERATIONS`), for a game whose national slots are grouped by
        region (`ranked_slot_map`'s `regions`). None by default."""
        return {}

    def own_national_slot(self, rom_path: Path, team: Team) -> int | None:
        """The slot the ROM holds national team `team` in, or None.

        By default the slot the game's `national_slot_map` pairs it with, for a
        game that has one.
        """
        slot_map = getattr(self, "national_slot_map", None)
        if slot_map is None:
            return None
        data = LeagueData(league=League(id=2021, name=""), teams=[TeamRoster(team=team)])
        return next((m.slot_index for m in slot_map(rom_path, data)), None)

    def club_fill_slots(self, rom_path: Path, taken: Collection[int]) -> list[int]:
        """The club slots a club fill may use, in the order it fills them, none of `taken`
        (the slots the leagues and the slot map already hold). None by default."""
        return []

    def libertadores_slots(self, rom_path: Path) -> list[int]:
        """The slots of the game's Copa Libertadores clubs, in the order a fill takes them.
        None by default."""
        return []

    def own_club_slot(self, rom_path: Path, team: Team) -> int | None:
        """The slot the ROM holds club `team` in, or None. None by default."""
        return None

    def club_fill_regions(self, rom_path: Path) -> dict[int, str]:
        """Each `club_fill_slots` slot's country (a UEFA code: "ENG", "FRA", ...), for a game
        whose club slots are grouped by league: a fill club takes a slot of its own country's
        group first (`nationals.place_ranked`'s `regions`). None by default."""
        return {}

    @staticmethod
    def _given_blocks(
        players: list[Player],
        blocks: list[tuple[Callable[[Player], bool], int]],
        total: int | None = None,
    ) -> list[Player]:
        """The caller's squad order, regrouped into a ROM's position blocks.

        `blocks` is `[(belongs, cap), ...]` in ROM order: each block takes the
        players `belongs` accepts, in the caller's order, up to `cap`. `total`
        tops the result up with whoever was left out (caller order) and cuts it
        there, the way the stat-ranked selections fill a short squad.
        """
        out: list[Player] = []
        used: set[int] = set()
        for belongs, cap in blocks:
            picked = [p for p in players if id(p) not in used and belongs(p)][:cap]
            used.update(id(p) for p in picked)
            out.extend(picked)
        if total is not None:
            out = Patcher._append_unused(out, players)[:total]
        return out

    @staticmethod
    def _append_unused(ordered: list[Player], everyone: list[Player]) -> list[Player]:
        """`ordered` followed by every player it left out, original order kept."""
        used = {id(p) for p in ordered}
        return ordered + [p for p in everyone if id(p) not in used]

    @abstractmethod
    def analyze_rom(self, rom_path: Path) -> RomInfo:
        """Inspect a ROM.

        Raise `RomError` only when the file is missing or unreadable, the
        filesystem's `OSError`s included. A readable file that is not this game
        must return `RomInfo(is_valid=False)` rather than raise: `retro-roster
        analyze` probes every registered patcher against one ROM.
        """

    @abstractmethod
    def fetch(
        self,
        *,
        season: int,
        league_id: int | None = None,
        on_progress: ProgressFn | None = None,
    ) -> LeagueData:
        """Pull roster data for one season.

        Raise `ApiError` on upstream failure. A failure that costs part of a
        fetch rather than all of it is not an exception: record it on the
        affected `TeamRoster.error` and carry on.
        """

    @abstractmethod
    def map_rosters(
        self,
        data: LeagueData,
        slot_mapping: list[SlotMapping] | None = None,
        *,
        order_as_given: bool = False,
    ) -> MappedRosters:
        """Reduce league data to this game's own record types.

        Call `self.check_slot_mapping(slot_mapping)` first, then validate the
        mapping's contents yourself and raise `MappingError`.

        `order_as_given=True` writes each `TeamRoster.players` in its own order
        (typically an edited `suggest_squad_order`), cut to the ROM's capacity,
        instead of re-selecting by stats. Games whose ROM groups players by
        position keep those groups and apply the caller's order within each.
        """

    @abstractmethod
    def patch(
        self,
        *,
        rom_path: Path,
        output_path: Path,
        rosters: MappedRosters,
        on_progress: ProgressFn | None = None,
        **options: Any,
    ) -> PatchResult:
        """Write the patched ROM.

        Raise `RomError` on any write failure, the filesystem's `OSError`s
        included. An unwritable `--out` *directory* is not this — the CLI creates
        it before calling, and reports `StorageError`.
        """
