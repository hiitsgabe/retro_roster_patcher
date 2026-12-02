"""Read the Winning Run cartridge's batter and pitcher tables."""

from __future__ import annotations

import os

from .models import (
    ANALYZED_SLOTS,
    BATS_CODES,
    BATTER_LENGTH,
    BATTERS_AT,
    BATTERS_PER_TEAM,
    GROWN_SIZE,
    HEADER_TITLE,
    NAME_LENGTH,
    PITCHER_LENGTH,
    PITCHERS_AT,
    PITCHERS_PER_TEAM,
    POSITION_CODES,
    RELIEVER,
    ROM_SIZE,
    THROWS_LEFT,
    WRBatter,
    WRBatterRatings,
    WRPitcher,
    WRPitcherRatings,
    WRRomInfo,
)

SMC_HEADER_SIZE = 512
TITLE_AT = 0xFFC0

_POSITION_OF = {code: name for name, code in POSITION_CODES.items()}
_BATS_OF = {code: name for name, code in BATS_CODES.items()}


def header_size(size: int) -> int:
    """Bytes of copier header in front of a `size`-byte file: 512 or 0."""
    return SMC_HEADER_SIZE if size % 1024 == SMC_HEADER_SIZE else 0


def _u16(data: bytes | bytearray, at: int) -> int:
    return int.from_bytes(data[at : at + 2], "little")


class WRRomReader:
    def __init__(self, rom_path: str):
        self.rom_path = rom_path
        self.data: bytearray | None = None
        self.header = 0

    def load(self) -> bool:
        if not os.path.exists(self.rom_path):
            return False
        try:
            with open(self.rom_path, "rb") as f:
                self.data = bytearray(f.read())
        except OSError:
            return False
        self.header = header_size(len(self.data))
        return True

    def validate(self) -> bool:
        if not self.data or len(self.data) - self.header not in (ROM_SIZE, GROWN_SIZE):
            return False
        at = self.header + TITLE_AT
        return bytes(self.data[at : at + len(HEADER_TITLE)]) == HEADER_TITLE

    def get_info(self) -> WRRomInfo:
        size = len(self.data) if self.data else 0
        valid = self.validate()
        return WRRomInfo(
            path=self.rom_path,
            size=size,
            is_valid=valid,
            has_header=self.header > 0,
            grown=valid and size - self.header == GROWN_SIZE,
            first_players=[self.read_batter(t, 0).name for t in ANALYZED_SLOTS] if valid else [],
        )

    def batter_offset(self, team: int, slot: int) -> int:
        return self.header + BATTERS_AT + (team * BATTERS_PER_TEAM + slot) * BATTER_LENGTH

    def pitcher_offset(self, team: int, slot: int) -> int:
        return self.header + PITCHERS_AT + (team * PITCHERS_PER_TEAM + slot) * PITCHER_LENGTH

    def _name(self, at: int) -> str:
        assert self.data is not None
        return bytes(self.data[at : at + NAME_LENGTH]).split(b"\0", 1)[0].decode("ascii", "replace")

    def read_batter(self, team: int, slot: int) -> WRBatter:
        assert self.data is not None
        at = self.batter_offset(team, slot)
        r = self.data[at : at + BATTER_LENGTH]
        return WRBatter(
            name=self._name(at),
            position=_POSITION_OF.get(r[15] & 0x0F, "DH"),
            bats=_BATS_OF.get(r[15] >> 4, "R"),
            games=r[16],
            at_bats=_u16(r, 17),
            runs=r[19],
            hits=_u16(r, 20),
            doubles=r[22],
            triples=r[23],
            home_runs=r[24],
            rbi=r[25],
            walks=r[26],
            steals=r[27],
            ratings=WRBatterRatings(
                hit_l=r[28] >> 4,
                hit_r=r[28] & 0xF,
                power=r[29] >> 4,
                speed=r[29] & 0xF,
                fielding=r[30] >> 4,
                arm=r[30] & 0xF,
            ),
            look=r[31],
            avg=_u16(r, 32),
            slg=_u16(r, 34),
        )

    def read_pitcher(self, team: int, slot: int) -> WRPitcher:
        assert self.data is not None
        at = self.pitcher_offset(team, slot)
        r = self.data[at : at + PITCHER_LENGTH]
        return WRPitcher(
            name=self._name(at),
            throws="L" if r[15] & THROWS_LEFT else "R",
            losses=r[15] & 0x0F,
            wins=r[16] & ~RELIEVER & 0xFF,
            reliever=bool(r[16] & RELIEVER),
            saves=r[17],
            games=r[18],
            innings=_u16(r, 19),
            hits=_u16(r, 21),
            runs=_u16(r, 23),
            walks=_u16(r, 25),
            strikeouts=_u16(r, 27),
            ratings=WRPitcherRatings(
                velocity=r[29] >> 4,
                control=r[29] & 0xF,
                stamina=r[30] >> 4,
                hitting=r[30] & 0xF,
                fielding=r[31] >> 4,
                throw=r[31] & 0xF,
            ),
            look=r[32],
            special=r[33],
            era=r[35] * 100 + r[34],
            br9=r[37] * 100 + r[36],
            so9=r[39] * 100 + r[38],
        )


__all__ = ["WRRomReader", "header_size"]
