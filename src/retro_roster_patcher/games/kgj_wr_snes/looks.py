"""Each player's look byte in Ken Griffey Jr.'s Winning Run.

One byte per record picks the sprite: bits 4-5 are the complexion (0x00
light, 0x20 brown, 0x10 dark, measured on probe records at the plate: the
same batter's face averages 183/125/105, 137/84/54 and 114/55/39 RGB) and bit
1 a second head for each complexion. The cartridge's 700 club
records use only the six values in `VALUES` (0x14 once, 0x30 never); the
complexion comes from the player's head shot (`core.skin`), the head bit from
a stable pick weighted like the cartridge's.
"""

from __future__ import annotations

from collections.abc import Mapping

from ...core.looks import pick
from .models import WRTeamRecord

VALUES: tuple[int, ...] = (0x00, 0x02, 0x10, 0x12, 0x20, 0x22)
SKIN_MASK = 0x30
SKIN_VALUES: tuple[int, ...] = (0x00, 0x20, 0x10)
#: The ITA (`core.skin`) between the three complexions, lightest first, set
#: on the 2026 ESPN faces: Naylor (32) and Munoz (35) light, Julio Rodriguez
#: (18) to Guerrero (-17) brown, Luis Robert (-33) and darker dark. The league
#: comes out about 65/31/4 %; the cartridge's batters are 45/18/37 %.
SKIN_CUTS: tuple[float, ...] = (25.0, -25.0)
#: A player without a head shot: complexions weighted like the 2026 faces.
SKIN_WITHOUT_PHOTO = (65, 31, 4)
HEAD_BIT = 0x02
#: How many of the cartridge's batters of each complexion have each head.
_HEADS_BY_SKIN = ((80, 108), (27, 49), (50, 105))


def look(player_id: int, tone: int | None) -> int:
    """The look byte for `tone` (an index into `SKIN_VALUES`, None for no
    head shot), the head a stable pick from the player's id."""
    if tone is None:
        tone = pick(SKIN_WITHOUT_PHOTO, f"skin:{player_id}")
    tone = max(0, min(len(SKIN_VALUES) - 1, tone))
    head = pick(_HEADS_BY_SKIN[tone], f"head:{player_id}")
    return SKIN_VALUES[tone] | (HEAD_BIT if head else 0)


def dress(team: WRTeamRecord, tones: Mapping[int, int]) -> None:
    """Every record's look from its player's tone (by id), or the pick for no
    head shot."""
    for record in (*team.batters, *team.pitchers):
        if record is not None:
            record.look = look(record.player_id, tones.get(record.player_id))
