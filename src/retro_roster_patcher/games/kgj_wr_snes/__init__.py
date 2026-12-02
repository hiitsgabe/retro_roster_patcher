"""Ken Griffey Jr.'s Winning Run, for the SNES.

Rare's 1996 sequel: a 4 MiB HiROM whose 34 teams (28 clubs, two All-Star
teams, the two 1998 expansion clubs and two Nintendo teams) hold 15 batters
and 10 pitchers each in plain ASCII records at fixed offsets. Teams map to
ROM slots automatically by abbreviation.
"""

from .patcher import KGJWRPatcher

__all__ = ["KGJWRPatcher"]
