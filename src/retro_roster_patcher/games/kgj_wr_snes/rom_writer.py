"""Write batter and pitcher records into the Winning Run cartridge."""

from __future__ import annotations

import os

from ...formats import snes
from .models import (
    BATS_CODES,
    GROWN_SIZE,
    NAME_LENGTH,
    PITCHER_BATS_LEFT,
    POSITION_CODES,
    RELIEVER,
    STARTERS_PER_TEAM,
    THROWS_LEFT,
    WRBatter,
    WRBatterRatings,
    WRPitcher,
    WRPitcherRatings,
    WRTeamRecord,
)
from .rom_reader import WRRomReader, header_size


def encode_name(name: str) -> bytes:
    """`name` as the 15-byte field: upper ASCII, NUL-terminated and padded."""
    text = name.upper().encode("ascii", "replace")
    if len(text) >= NAME_LENGTH:
        raise ValueError(f"Name {name!r} does not fit {NAME_LENGTH - 1} characters")
    return text.ljust(NAME_LENGTH, b"\0")


def _u8(value: int) -> int:
    return max(0, min(255, value))


def _u16(value: int) -> bytes:
    return max(0, min(0xFFFF, value)).to_bytes(2, "little")


def _nibbles(*values: int) -> bytes:
    clamped = [max(0, min(15, v)) for v in values]
    return bytes((clamped[i] << 4) | clamped[i + 1] for i in range(0, len(clamped), 2))


def _pack_batter_ratings(r: WRBatterRatings) -> bytes:
    return _nibbles(r.hit_l, r.hit_r, r.power, r.speed, r.fielding, r.arm)


def _pack_pitcher_ratings(r: WRPitcherRatings) -> bytes:
    return _nibbles(r.velocity, r.control, r.stamina, r.spare, r.fielding, r.throw)


def _hundredths(value: int) -> bytes:
    """A card figure such as 4.29 as the record keeps it: 29 then 4."""
    whole, frac = divmod(max(0, min(9999, value)), 100)
    return bytes((frac, whole))


class WRRomWriter:
    def __init__(self, rom_path: str, output_path: str, *, looks: bool = True):
        self.rom_path = rom_path
        self.output_path = output_path
        self.reader = WRRomReader(rom_path)
        self.data = bytearray()
        self.looks = looks

    def load(self) -> bool:
        if not (self.reader.load() and self.reader.validate() and self.reader.data):
            return False
        self.data = bytearray(self.reader.data)
        return True

    def _put(self, at: int, record: bytes, look_at: int) -> None:
        if not self.looks:
            record = record[:look_at] + bytes([self.data[at + look_at]]) + record[look_at + 1 :]
        self.data[at : at + len(record)] = record

    def write_batter(self, team: int, slot: int, b: WRBatter) -> None:
        record = (
            encode_name(b.name)
            + bytes((BATS_CODES[b.bats] << 4 | POSITION_CODES[b.position], _u8(b.games)))
            + _u16(b.at_bats)
            + bytes([_u8(b.runs)])
            + _u16(b.hits)
            + bytes(_u8(v) for v in (b.doubles, b.triples, b.home_runs, b.rbi, b.walks, b.steals))
            + _pack_batter_ratings(b.ratings)
            + bytes([_u8(b.look)])
            + _u16(b.avg)
            + _u16(b.slg)
        )
        self._put(self.reader.batter_offset(team, slot), record, 31)

    def write_pitcher(self, team: int, slot: int, p: WRPitcher) -> None:
        hand = (THROWS_LEFT | PITCHER_BATS_LEFT) if p.throws == "L" else 0
        reliever = RELIEVER if slot >= STARTERS_PER_TEAM else 0
        record = (
            encode_name(p.name)
            + bytes((hand | min(15, p.losses), reliever | min(127, p.wins), _u8(p.saves)))
            + bytes([_u8(p.games)])
            + b"".join(_u16(v) for v in (p.innings, p.hits, p.runs, p.walks, p.strikeouts))
            + _pack_pitcher_ratings(p.ratings)
            + bytes((_u8(p.look), _u8(p.special)))
            + _hundredths(p.era)
            + _hundredths(p.br9)
            + _hundredths(p.so9)
            + b"\0"
        )
        self._put(self.reader.pitcher_offset(team, slot), record, 32)

    def write_team(self, team: int, record: WRTeamRecord) -> int:
        written = 0
        for slot, batter in enumerate(record.batters):
            if batter is not None:
                self.write_batter(team, slot, batter)
                written += 1
        for slot, pitcher in enumerate(record.pitchers):
            if pitcher is not None:
                self.write_pitcher(team, slot, pitcher)
                written += 1
        return written

    def update_checksum(self) -> None:
        """Rewrite the header checksum over the image without its copier header.
        Run it after every other writer; `finalize` leaves it alone."""
        start = header_size(len(self.data))
        headers: tuple[int, ...] = (snes.HIROM_HEADER,)
        if len(self.data) - start == GROWN_SIZE:
            headers += (snes.EXHIROM_HEADER,)
        self.data[start:] = snes.fix_checksum(self.data[start:], headers=headers)

    def finalize(self) -> bool:
        if not self.data:
            return False
        try:
            output_dir = os.path.dirname(self.output_path)
            if output_dir:
                os.makedirs(output_dir, exist_ok=True)
            with open(self.output_path, "wb") as f:
                f.write(self.data)
                f.flush()
                os.fsync(f.fileno())
            return True
        except OSError:
            return False
