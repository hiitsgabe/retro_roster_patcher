from pathlib import Path

import pytest

from retro_roster_patcher import get_patcher, list_patchers
from retro_roster_patcher.core.errors import CapabilityError
from retro_roster_patcher.core.models import MappedRosters, PatchResult, RomInfo, SlotMapping
from retro_roster_patcher.core.patcher import Patcher
from retro_roster_patcher.sports import League, LeagueData, Player
from retro_roster_patcher.sports.lineup import parse_shape


class FakePatcher(Patcher):
    """Minimal concrete patcher used to exercise the base class."""

    game_id = "fake"
    platform = "genesis"
    sport = "hockey"
    requires_slot_mapping = False
    # Widened from the inferred `tuple[str]` so subclasses may declare no providers.
    providers: tuple[str, ...] = ("espn",)

    def analyze_rom(self, rom_path):
        return RomInfo(path=str(rom_path), size=0, game_id=self.game_id)

    def fetch(self, *, season, league_id=None, on_progress=None):
        return LeagueData(league=League(id=1, name="NHL", country="US"), teams=[])

    def map_rosters(self, data, slot_mapping=None):
        self.check_slot_mapping(slot_mapping)
        return MappedRosters(game_id=self.game_id)

    def patch(self, *, rom_path, output_path, rosters, on_progress=None, **options):
        return PatchResult(output_path=str(output_path))


class SlotPatcher(FakePatcher):
    game_id = "fake-slots"
    requires_slot_mapping = True


class NoProviderPatcher(FakePatcher):
    game_id = "fake-no-providers"
    providers = ()


class UndecoratedPatcher(Patcher):
    """A patcher written but not yet put through `@register`.

    Nothing stamps its capabilities, so `game_id` keeps the ABC's empty
    placeholder and `providers` stays empty. This is the state of anyone
    part-way through writing the first real patcher.
    """

    requires_slot_mapping = True

    def analyze_rom(self, rom_path): ...

    def fetch(self, *, season, league_id=None, on_progress=None): ...

    def map_rosters(self, data, slot_mapping=None): ...

    def patch(self, *, rom_path, output_path, rosters, on_progress=None, **options): ...


def test_the_abc_cannot_be_instantiated_directly():
    with pytest.raises(TypeError):
        Patcher(cache_dir=Path("/tmp"))  # type: ignore[abstract]


def test_the_four_interface_methods_are_all_abstract():
    # Without this, dropping @abstractmethod from one method still leaves the
    # instantiation test green, and a subclass forgetting it returns None.
    assert Patcher.__abstractmethods__ == frozenset(
        {"analyze_rom", "fetch", "map_rosters", "patch"}
    )


def test_constructor_stores_the_common_arguments():
    seen = []
    patcher = FakePatcher(cache_dir=Path("/tmp/cache"), provider="espn", on_status=seen.append)
    assert patcher.cache_dir == Path("/tmp/cache")
    assert patcher.provider == "espn"
    patcher.status("hello")
    assert seen == ["hello"]


def test_a_string_cache_dir_is_normalised_to_a_path():
    # Callers across the JSON boundary (NDJSON IPC, CLI) can only pass strings.
    patcher = FakePatcher(cache_dir="/tmp/cache")
    assert patcher.cache_dir == Path("/tmp/cache")


def test_status_and_partial_are_no_ops_when_no_callback_was_given():
    patcher = FakePatcher(cache_dir=Path("/tmp"))
    patcher.status("no listener, no crash")
    patcher.partial({"teams": []})


def test_partial_forwards_to_the_callback():
    seen = []
    patcher = FakePatcher(cache_dir=Path("/tmp"), on_partial=seen.append)
    patcher.partial({"teams": []})
    assert seen == [{"teams": []}]


def test_a_cache_dir_is_the_only_thing_construction_needs():
    # `retro-roster analyze` instantiates every registered patcher just to
    # inspect a ROM. Reading a ROM never touches the network, so construction
    # must demand nothing beyond somewhere to cache.
    assert SlotPatcher(cache_dir=Path("/tmp")).cache_dir == Path("/tmp")


def test_an_api_key_argument_is_refused_rather_than_ignored():
    # `api_key` was a keyword parameter here while a provider still took a
    # credential. It is gone rather than accepted and dropped: a caller still
    # passing one believes a credential is in use, and a parameter that silently
    # does nothing never tells them otherwise. This pins that they get
    # `TypeError` at the call site instead.
    with pytest.raises(TypeError):
        FakePatcher(cache_dir=Path("/tmp"), api_key="k")  # type: ignore[call-arg]


def test_fetch_needs_no_credential():
    patcher = SlotPatcher(cache_dir=Path("/tmp"))
    data = patcher.fetch(season=2024)
    assert data.league.name == "NHL"
    assert data.teams == []


def test_unknown_provider_is_rejected():
    with pytest.raises(
        CapabilityError, match=r"does not support provider 'nope'\. Supported: espn"
    ):
        FakePatcher(cache_dir=Path("/tmp"), provider="nope")


def test_a_patcher_declaring_no_providers_rejects_any_provider():
    # An empty `providers` tuple means "takes no provider", not "takes anything".
    with pytest.raises(
        CapabilityError, match=r"does not support provider 'espn'\. Supported: none"
    ):
        NoProviderPatcher(cache_dir=Path("/tmp"), provider="espn")


def test_provider_is_none_when_none_are_declared():
    assert NoProviderPatcher(cache_dir=Path("/tmp")).provider is None


def test_guard_errors_name_the_class_when_game_id_is_unset():
    # Before `@register` stamps a game_id, an error built from it alone would
    # read " requires a slot mapping" — a leading space and no subject.
    patcher = UndecoratedPatcher(cache_dir=Path("/tmp"))
    assert patcher.game_id == ""
    with pytest.raises(CapabilityError, match="UndecoratedPatcher requires a slot mapping"):
        patcher.check_slot_mapping(None)
    with pytest.raises(CapabilityError, match="UndecoratedPatcher does not support provider"):
        UndecoratedPatcher(cache_dir=Path("/tmp"), provider="espn")


def test_provider_defaults_to_the_first_declared_one():
    assert FakePatcher(cache_dir=Path("/tmp")).provider == "espn"


def test_slot_mapping_on_an_auto_mapping_patcher_raises():
    patcher = FakePatcher(cache_dir=Path("/tmp"))
    with pytest.raises(CapabilityError, match="does not use slot mappings"):
        patcher.map_rosters(
            LeagueData(league=League(id=1, name="NHL", country="US"), teams=[]),
            slot_mapping=[SlotMapping(slot_index=0, team_id=1)],
        )


def test_missing_slot_mapping_on_a_slot_patcher_raises():
    patcher = SlotPatcher(cache_dir=Path("/tmp"))
    with pytest.raises(CapabilityError, match="requires a slot mapping"):
        patcher.map_rosters(LeagueData(league=League(id=1, name="NHL", country="US"), teams=[]))


def test_an_empty_slot_mapping_list_counts_as_missing():
    patcher = SlotPatcher(cache_dir=Path("/tmp"))
    with pytest.raises(CapabilityError, match="requires a slot mapping"):
        patcher.map_rosters(
            LeagueData(league=League(id=1, name="NHL", country="US"), teams=[]),
            slot_mapping=[],
        )


def test_the_happy_paths_pass_the_guard():
    auto = FakePatcher(cache_dir=Path("/tmp")).map_rosters(
        LeagueData(league=League(id=1, name="NHL", country="US"), teams=[])
    )
    assert auto.game_id == "fake"
    slotted = SlotPatcher(cache_dir=Path("/tmp")).map_rosters(
        LeagueData(league=League(id=1, name="NHL", country="US"), teams=[]),
        slot_mapping=[SlotMapping(slot_index=0, team_id=1)],
    )
    assert slotted.game_id == "fake-slots"


def _squad(*positions):
    """One `Player` per position, named position + index so order reads off the names."""
    return [Player(id=i, name=f"{pos}{i}", position=pos) for i, pos in enumerate(positions)]


def _is(position):
    return lambda p: p.position == position


def test_given_blocks_keep_the_callers_order_inside_each_block():
    squad = _squad("F", "G", "D", "F", "G", "D")
    picked = Patcher._given_blocks(squad, [(_is("G"), 5), (_is("F"), 5), (_is("D"), 5)])
    assert [p.name for p in picked] == ["G1", "G4", "F0", "F3", "D2", "D5"]


def test_given_blocks_cap_each_block_and_drop_the_rest_without_a_total():
    squad = _squad("G", "F", "G", "F", "G", "F")
    picked = Patcher._given_blocks(squad, [(_is("G"), 2), (_is("F"), 1)])
    assert [p.name for p in picked] == ["G0", "G2", "F1"]


def test_given_blocks_never_use_a_player_twice():
    # Both blocks accept everyone: the second takes up where the first stopped.
    squad = _squad("F", "F", "F", "F")
    picked = Patcher._given_blocks(squad, [(lambda p: True, 2), (lambda p: True, 3)])
    assert [p.name for p in picked] == ["F0", "F1", "F2", "F3"]


def test_given_blocks_top_up_to_the_total_with_leftovers_in_caller_order():
    # Blocks take G0 and F1; the leftovers follow in the caller's order (F2, G3,
    # D4, ...) and the result is cut at the total.
    squad = _squad("G", "F", "F", "G", "D", "F", "G")
    picked = Patcher._given_blocks(squad, [(_is("G"), 1), (_is("F"), 1)], total=4)
    assert [p.name for p in picked] == ["G0", "F1", "F2", "G3"]


def test_given_blocks_cut_to_the_total_even_when_the_blocks_overflow_it():
    squad = _squad("F", "F", "F", "F", "F")
    picked = Patcher._given_blocks(squad, [(_is("F"), 5)], total=3)
    assert [p.name for p in picked] == ["F0", "F1", "F2"]


def test_given_blocks_with_a_total_past_the_squad_return_everyone_once():
    squad = _squad("D", "G", "F")
    picked = Patcher._given_blocks(squad, [(_is("G"), 1)], total=10)
    assert [p.name for p in picked] == ["G1", "D0", "F2"]


def test_the_base_declares_no_kits_slot_groups_or_nationals():
    assert Patcher.supports_kits is False
    assert Patcher.supports_looks is False
    assert Patcher.slot_groups == ()
    assert Patcher.max_leagues == 1
    assert Patcher.supports_nationals is False and Patcher.national_slot_base is None
    assert FakePatcher(cache_dir=Path("/tmp")).kit_templates(Path("rom.bin")) == []


def test_every_game_takes_no_more_leagues_than_it_has_slot_groups():
    for info in list_patchers():
        cls = get_patcher(info.game_id)
        assert 1 <= cls.max_leagues <= max(1, len(cls.slot_groups)), info.game_id
    # WE2002's groups are Master League and national-only slots, not leagues.
    assert get_patcher("we2002").max_leagues == 1
    # PES 2013 names five leagues; a league in "Other" would get no name.
    assert get_patcher("pes2013-ps2").max_leagues == 5


def test_every_soccer_game_writes_a_formation():
    soccer = [info.game_id for info in list_patchers() if info.sport == "soccer"]
    assert soccer == ["iss-deluxe-snes", "iss-snes", "iss2000-n64", "pes2013-ps2", "we2002"]
    for game in soccer:
        cls = get_patcher(game)
        assert cls.writes_formation is True, game
        assert cls.formations, game


def test_a_patcher_writes_a_formation_exactly_when_it_offers_shapes_it_can_read():
    # Every registered patcher, whatever its sport: the app builds its selector from `formations`
    # and colours the lines by what `parse_shape` reads, so an offered shape must be three lines
    # of ten outfield players, read as its own counts (a four-line one would be folded).
    for info in list_patchers():
        cls = get_patcher(info.game_id)
        assert cls.writes_formation == bool(cls.formations), info.game_id
        for shape in cls.formations:
            assert parse_shape(shape) == tuple(map(int, shape.split("-"))), (info.game_id, shape)


def test_pes2013_writes_the_six_shapes_its_twelve_presets_come_in():
    cls = get_patcher("pes2013-ps2")
    assert cls.writes_formation is True
    assert cls.formations == ("4-4-2", "4-3-3", "4-5-1", "3-5-2", "3-4-3", "5-4-1")


def test_we2002_writes_the_eight_shapes_its_sixteen_presets_come_in():
    cls = get_patcher("we2002")
    assert cls.writes_formation is True
    assert cls.formations == (
        "4-5-1",
        "4-4-2",
        "4-3-3",
        "3-6-1",
        "3-5-2",
        "3-4-3",
        "5-4-1",
        "5-3-2",
    )


def test_iss_writes_the_seven_formations_the_cartridge_has():
    cls = get_patcher("iss-snes")
    assert cls.writes_formation is True
    assert cls.formations == ("4-4-2", "4-3-3", "3-4-3", "5-3-2", "4-5-1", "3-5-2", "4-2-4")


def test_iss_deluxe_writes_the_formations_real_clubs_use():
    cls = get_patcher("iss-deluxe-snes")
    assert cls.writes_formation is True
    assert cls.formations == (
        "4-4-2",
        "4-3-3",
        "4-5-1",
        "3-5-2",
        "3-4-3",
        "5-3-2",
        "5-4-1",
        "4-2-4",
    )


class LeaguePatcher(FakePatcher):
    game_id = "fake-leagues"
    providers = ("espn", "nhl", "liiga", "shl")
    league_providers = ("liiga", "shl")


def test_a_comma_list_of_leagues_is_split():
    patcher = LeaguePatcher(cache_dir="/tmp/cache", provider="liiga, shl")
    assert patcher.leagues == ("liiga", "shl")
    assert patcher.provider == "espn"


def test_a_plain_provider_names_no_leagues():
    assert LeaguePatcher(cache_dir="/tmp/cache", provider="nhl").leagues == ()
    assert LeaguePatcher(cache_dir="/tmp/cache").leagues == ()


def test_an_unknown_league_in_the_list_is_rejected():
    with pytest.raises(CapabilityError, match="'khl'"):
        LeaguePatcher(cache_dir="/tmp/cache", provider="liiga,khl")


def test_espn_with_a_league_is_rejected():
    with pytest.raises(CapabilityError, match="always comes from ESPN"):
        LeaguePatcher(cache_dir="/tmp/cache", provider="liiga,espn")


def test_a_slot_map_with_other_leagues_is_refused_not_ignored():
    patcher = LeaguePatcher(cache_dir="/tmp/cache", provider="liiga")
    with pytest.raises(CapabilityError, match="does not use slot mappings"):
        patcher.check_slot_mapping([SlotMapping(slot_index=0, team_id=1)])


class BaseballLeaguePatcher(FakePatcher):
    game_id = "fake-baseball-leagues"
    sport = "baseball"
    providers = ("espn", "aaa", "npb")
    league_providers = ("aaa", "npb")


def test_a_baseball_patcher_names_the_mlb_fill():
    with pytest.raises(CapabilityError, match="MLB fill always comes from ESPN"):
        BaseballLeaguePatcher(cache_dir="/tmp/cache", provider="aaa,espn")
