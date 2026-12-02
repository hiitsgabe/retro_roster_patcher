"""Reduce ESPN's players, season lines and splits to Winning Run records.

Every rating is a rank: the player's rate (hits per at-bat against each hand,
extra bases per at-bat, steals per plate appearance, dWAR per fielding inning
within his position, innings per appearance within his role, strikeouts and
walks per inning) is shrunk toward the league's and placed on the spread of
values the retail cartridge gives its own 420 batters or 280 pitchers, so a
patched league looks like the one Rare shipped.
"""

from __future__ import annotations

import dataclasses
from collections.abc import Iterable, Mapping

from ...core.looks import pick
from ...core.text import to_ascii
from ...sports.models import Player
from ..kgj_mlb_snes.stat_mapper import (
    MIN_IP,
    MIN_PA,
    KGJLeague,
    KGJStatMapper,
    _innings,
    _stat,
    fielding_sample,
    usage_sample,
)
from .models import (
    MODERN_MLB_TO_WR,
    NAME_LENGTH,
    POSITION_CODES,
    WRBatter,
    WRBatterRatings,
    WRPitcher,
    WRPitcherRatings,
)

#: How many of the cartridge's 420 club batters hold each value 0-15 of a rating.
RETAIL_BATTER: dict[str, tuple[int, ...]] = {
    "hit_l": (0, 0, 2, 8, 15, 59, 23, 69, 32, 68, 48, 56, 10, 20, 1, 9),
    "hit_r": (0, 0, 1, 9, 24, 40, 31, 53, 35, 87, 46, 54, 14, 11, 2, 13),
    "power": (0, 0, 2, 20, 28, 68, 16, 43, 29, 55, 41, 61, 19, 21, 8, 9),
    "speed": (0, 0, 1, 14, 53, 101, 15, 51, 10, 35, 20, 52, 23, 18, 4, 23),
}
#: The same for Arm and Fielding, by the position the batter plays.
RETAIL_GLOVE: dict[str, dict[str, tuple[int, ...]]] = {
    "arm": {
        "C": (0, 0, 0, 0, 1, 6, 2, 6, 4, 4, 3, 7, 7, 7, 2, 1),
        "1B": (0, 0, 1, 3, 4, 14, 2, 9, 5, 12, 0, 3, 0, 0, 0, 0),
        "2B": (0, 0, 0, 0, 1, 7, 3, 9, 4, 14, 0, 2, 1, 1, 0, 0),
        "3B": (0, 0, 0, 3, 2, 14, 5, 7, 3, 10, 5, 3, 0, 0, 0, 0),
        "SS": (0, 0, 0, 5, 5, 11, 3, 6, 0, 12, 5, 6, 2, 3, 0, 2),
        "LF": (0, 0, 0, 2, 1, 10, 2, 13, 1, 12, 1, 6, 1, 0, 0, 0),
        "CF": (0, 0, 1, 3, 3, 9, 1, 7, 2, 12, 2, 7, 2, 1, 2, 0),
        "RF": (0, 0, 0, 2, 0, 10, 2, 12, 2, 7, 3, 2, 0, 0, 0, 0),
        "DH": (0, 0, 0, 4, 10, 5, 2, 1, 0, 0, 0, 0, 0, 0, 0, 0),
    },
    "fielding": {
        "C": (0, 0, 0, 1, 3, 12, 8, 6, 3, 6, 3, 2, 0, 3, 1, 2),
        "1B": (0, 0, 0, 4, 2, 15, 3, 12, 3, 11, 0, 3, 0, 0, 0, 0),
        "2B": (0, 0, 0, 0, 4, 13, 5, 6, 7, 5, 1, 1, 0, 0, 0, 0),
        "3B": (0, 0, 0, 3, 1, 16, 5, 15, 1, 8, 0, 0, 1, 0, 0, 2),
        "SS": (0, 0, 0, 2, 6, 18, 5, 7, 5, 8, 1, 2, 1, 4, 0, 1),
        "LF": (0, 0, 0, 0, 1, 10, 4, 11, 3, 10, 0, 4, 5, 1, 0, 0),
        "CF": (0, 0, 0, 1, 4, 13, 2, 4, 2, 11, 3, 5, 3, 2, 1, 1),
        "RF": (0, 0, 0, 2, 1, 5, 5, 5, 2, 9, 5, 1, 3, 1, 0, 1),
        "DH": (0, 0, 0, 4, 9, 5, 3, 1, 0, 0, 0, 0, 0, 0, 0, 0),
    },
}
#: The 280 club pitchers' Control and Velocity, and Stamina by role.
RETAIL_PITCHER: dict[str, tuple[int, ...]] = {
    "control": (0, 10, 9, 32, 20, 33, 19, 40, 14, 45, 23, 13, 6, 13, 0, 3),
    "velocity": (0, 0, 0, 10, 1, 13, 11, 36, 13, 35, 29, 33, 25, 26, 11, 37),
    "stamina_sp": (0, 3, 0, 7, 4, 16, 17, 23, 12, 23, 15, 9, 6, 2, 0, 3),
    "stamina_rp": (0, 19, 40, 39, 8, 13, 0, 14, 0, 0, 4, 1, 2, 0, 0, 0),
}
#: The cartridge's median ratings by position, for a batter without a usable line.
BATTER_DEFAULTS: dict[str, WRBatterRatings] = {
    "C": WRBatterRatings(7, 7, 8, 5, 10, 7),
    "1B": WRBatterRatings(9, 8, 9, 5, 7, 7),
    "2B": WRBatterRatings(9, 9, 8, 9, 8, 6),
    "3B": WRBatterRatings(7, 8, 9, 5, 7, 7),
    "SS": WRBatterRatings(7, 8, 7, 7, 8, 6),
    "LF": WRBatterRatings(9, 9, 9, 11, 7, 7),
    "CF": WRBatterRatings(9, 9, 8, 11, 8, 8),
    "RF": WRBatterRatings(9, 9, 9, 11, 7, 8),
    "DH": WRBatterRatings(9, 9, 10, 5, 4, 4),
}
#: The same for starters and relievers (`spare` is 0 on every cartridge record).
PITCHER_DEFAULTS: dict[str, WRPitcherRatings] = {
    "SP": WRPitcherRatings(7, 7, 9, 0, 5, 5),
    "RP": WRPitcherRatings(3, 6, 11, 0, 3, 3),
}
#: The Special pitch codes the cartridge uses and how many pitchers throw each.
SPECIAL_VALUES: tuple[int, ...] = (4, 5, 6, 7, 9, 10)
SPECIAL_WEIGHTS: tuple[int, ...] = (79, 52, 56, 37, 5, 51)

#: What a sample is shrunk toward the league rate by: at-bats, plate
#: appearances, fielding innings, appearances or innings pitched.
SHRINK = {
    "hit_l": 150.0,
    "hit_r": 150.0,
    "power": 300.0,
    "speed": 300.0,
    "glove": 300.0,
    "stamina_sp": 10.0,
    "stamina_rp": 10.0,
    "control": 60.0,
    "velocity": 60.0,
}
#: A suffix the name keeps as its last word.
SUFFIXES = frozenset({"JR", "SR", "II", "III", "IV"})
#: The figures a record gets when ESPN has no line at all.
EMPTY_AVG, EMPTY_SLG, EMPTY_ERA, EMPTY_BR9, EMPTY_SO9 = 250, 350, 400, 1200, 700
#: Where ESPN's generic labels and a benched pitcher bat.
_CARD_POSITION = {"OF": "CF", "IF": "2B", "P": "DH"}


def fold_name(full_name: str) -> str:
    """`full_name` as the 14 characters the record holds: plain upper ASCII
    without periods; a name that does not fit keeps the first initial and the
    rest, then is cut."""
    words = to_ascii(full_name).replace(".", "").upper().split()
    if not words:
        return "A PLAYER"
    name = " ".join(words)
    if len(name) >= NAME_LENGTH and len(words) > 1:
        name = words[0][0] + " " + " ".join(words[1:])
    return name[: NAME_LENGTH - 1]


class WRLeague(KGJLeague):
    """`KGJLeague` with each group's own shrink (`SHRINK`); a glove group is
    `glove:<position>`."""

    @classmethod
    def of(cls, samples: Iterable[tuple[str, tuple[float, float] | None]]) -> WRLeague:
        league = super().of(samples)
        assert isinstance(league, WRLeague)
        return league

    def rate(self, group: str, sample: tuple[float, float]) -> float:
        total, n = sample
        k = SHRINK[group.split(":")[0]]
        return (total + self.rates.get(group, total / n) * k) / (n + k)


def _hand_sample(splits: Mapping, hand: str, line: Mapping) -> tuple[float, float] | None:
    hits, at_bats = _stat(splits, f"vs{hand}.H"), _stat(splits, f"vs{hand}.AB")
    if hits is None or not at_bats:
        hits, at_bats = _stat(line, "H"), _stat(line, "AB")
    return (hits, at_bats) if hits is not None and at_bats else None


def _batter_samples(
    position: str, line: Mapping, fielding: Mapping, splits: Mapping
) -> dict[str, tuple[float, float]]:
    out: dict[str, tuple[float, float]] = {}
    if (_stat(line, "PA") or 0) >= MIN_PA:
        for hand in ("L", "R"):
            if sample := _hand_sample(splits, hand, line):
                out[f"hit_{hand.lower()}"] = sample
        at_bats, hits, slg = _stat(line, "AB"), _stat(line, "H"), _stat(line, "SLG")
        if at_bats and hits is not None and slg is not None:
            out["power"] = (slg * at_bats - hits, at_bats)
        pa, sb = _stat(line, "PA"), _stat(line, "SB")
        if pa and sb is not None:
            out["speed"] = (sb + 2 * (_stat(line, "3B") or 0), pa)
    if glove := fielding_sample(fielding):
        out[f"glove:{position}"] = glove
    return out


def _pitcher_samples(is_starter: bool, line: Mapping) -> dict[str, tuple[float, float]]:
    out: dict[str, tuple[float, float]] = {}
    ip = _innings(_stat(line, "IP") or 0.0)
    if ip < MIN_IP:
        return out
    if usage := usage_sample(line):
        out["stamina_sp" if is_starter else "stamina_rp"] = usage
    if (bb := _stat(line, "BB")) is not None:
        out["control"] = (-bb, ip)
    if (k := _stat(line, "K")) is not None:
        out["velocity"] = (k, ip)
    return out


def _per_nine(numerator: float | None, ip: float) -> int | None:
    return None if numerator is None or not ip else round(numerator / ip * 900)


def _hundredths(value: float | None, default: int) -> int:
    return default if value is None else round(value * 100)


def _int(line: Mapping, key: str) -> int:
    return int(_stat(line, key) or 0)


class WRStatMapper:
    select = KGJStatMapper()

    def position(self, player: Player) -> str:
        pos = self.select._normalize_position(player.position, self.select.is_pitcher(player))
        return pos if pos in POSITION_CODES else _CARD_POSITION.get(pos, "CF")

    def league(self, lines: Iterable[tuple[Player, Mapping, Mapping, Mapping]]) -> WRLeague:
        """What the ratings rank against: every fetched (player, season line,
        fielding line, splits)."""
        pairs: list[tuple[str, tuple[float, float] | None]] = []
        for player, line, fielding, splits in lines:
            if self.select.is_pitcher(player):
                samples = _pitcher_samples((player.position or "").upper() == "SP", line)
            else:
                samples = _batter_samples(self.position(player), line, fielding, splits)
            pairs.extend(samples.items())
        return WRLeague.of(pairs)

    def map_batter(
        self,
        player: Player,
        line: Mapping,
        fielding: Mapping,
        splits: Mapping,
        league: WRLeague | None,
    ) -> WRBatter:
        position = self.position(player)
        samples = _batter_samples(position, line, fielding, splits)
        league = league or WRLeague.of(samples.items())
        ratings = dataclasses.replace(BATTER_DEFAULTS[position])
        for group in ("hit_l", "hit_r", "power", "speed"):
            if group in samples:
                setattr(ratings, group, league.rating(group, samples[group], RETAIL_BATTER[group]))
        if glove := samples.get(f"glove:{position}"):
            for group in ("arm", "fielding"):
                spread = RETAIL_GLOVE[group][position]
                setattr(ratings, group, league.rating(f"glove:{position}", glove, spread))
        avg, slg = _stat(line, "AVG"), _stat(line, "SLG")
        return WRBatter(
            name=fold_name(player.name),
            position=position,
            bats={"L": "L", "B": "S", "S": "S"}.get((player.bats or "").upper(), "R"),
            games=_int(line, "GP"),
            at_bats=_int(line, "AB"),
            runs=_int(line, "R"),
            hits=_int(line, "H"),
            doubles=_int(line, "2B"),
            triples=_int(line, "3B"),
            home_runs=_int(line, "HR"),
            rbi=_int(line, "RBI"),
            walks=_int(line, "BB"),
            steals=_int(line, "SB"),
            avg=EMPTY_AVG if avg is None else round(avg * 1000),
            slg=EMPTY_SLG if slg is None else round(slg * 1000),
            ratings=ratings,
            player_id=player.id,
            photo_url=player.photo_url,
        )

    def map_pitcher(
        self, player: Player, line: Mapping, is_starter: bool, league: WRLeague | None
    ) -> WRPitcher:
        samples = _pitcher_samples(is_starter, line)
        league = league or WRLeague.of(samples.items())
        ratings = dataclasses.replace(PITCHER_DEFAULTS["SP" if is_starter else "RP"])
        for group, field in (
            ("stamina_sp", "stamina"),
            ("stamina_rp", "stamina"),
            ("control", "control"),
            ("velocity", "velocity"),
        ):
            if group in samples:
                setattr(ratings, field, league.rating(group, samples[group], RETAIL_PITCHER[group]))
        ip = _innings(_stat(line, "IP") or 0.0)
        hits, walks, strikeouts = _stat(line, "H"), _stat(line, "BB"), _stat(line, "K")
        runners = None if hits is None or walks is None else hits + walks
        return WRPitcher(
            name=fold_name(player.name),
            throws="L" if self.select._throws(player) else "R",
            wins=_int(line, "W"),
            losses=_int(line, "L"),
            saves=_int(line, "SV"),
            games=_int(line, "GP"),
            innings=round(ip),
            hits=_int(line, "H"),
            runs=_int(line, "ER"),
            walks=_int(line, "BB"),
            strikeouts=_int(line, "K"),
            era=_hundredths(_stat(line, "ERA"), EMPTY_ERA),
            br9=_per_nine(runners, ip) or EMPTY_BR9,
            so9=_per_nine(strikeouts, ip) or EMPTY_SO9,
            special=SPECIAL_VALUES[pick(SPECIAL_WEIGHTS, f"{player.id}:special")],
            ratings=ratings,
            player_id=player.id,
            photo_url=player.photo_url,
            reliever=not is_starter,
        )

    def get_team_slot(self, code: str) -> int | None:
        return MODERN_MLB_TO_WR.get(code.upper())
