"""Shared data models for sports API clients (ESPN, the NHL API)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class League:
    id: int
    name: str
    country: str = ""
    country_code: str = ""
    logo_url: str = ""
    season: int = 0
    teams_count: int = 0
    # League-wide data a patcher fetched alongside the teams (NHL 2005's free
    # agents). Only the patcher that put a key here reads it back.
    extra: dict[str, Any] = field(default_factory=dict)


@dataclass
class Player:
    id: int
    name: str
    first_name: str = ""
    last_name: str = ""
    age: int = 0
    nationality: str = ""
    position: str = ""  # Soccer: "Goalkeeper"/"Defender"/etc. Hockey: "C"/"LW"/"RW"/"D"/"G"
    role: str = ""  # Soccer only, FotMob's roles: GK RB CB LB RWB LWB CDM CM CAM RM LM RW LW ST
    number: int | None = None
    photo_url: str = ""
    birth_date: str = ""  # ISO "YYYY-MM-DD"; "" when the provider gives none
    birth_city: str = ""
    birth_state: str = ""  # the province or state's postal code, e.g. "ON", "MN"
    # Optional hockey fields
    weight: float = 0.0  # lbs
    handedness: str = ""  # "L" or "R" (throw hand)
    bats: str = ""  # "L", "R", or "B" (bat hand, baseball only)
    height: float = 0.0  # inches (hockey, baseball); 0 when the provider gives none
    # Seasons played (ESPN basketball and baseball); 0 when the provider gives none.
    experience: int = 0


@dataclass
class PlayerStats:
    """Detailed per-season stats for one player, from whichever provider had them.

    Every count is `int` or `float` and never `None`, so `unsupplied` is what
    separates a filler `0` from a measured zero.
    """

    player_id: int
    appearances: int
    minutes: int
    goals: int
    assists: int
    shots_total: int
    shots_on: int
    passes_total: int
    passes_accuracy: float  # percentage
    tackles_total: int
    interceptions: int
    blocks: int
    duels_total: int
    duels_won: int
    dribbles_attempts: int
    dribbles_success: int
    fouls_committed: int
    fouls_drawn: int
    cards_yellow: int
    cards_red: int
    rating: float | None  # Provider's own average match rating, if it publishes one
    lineups: int = 0  # Times in starting XI
    saves: int = 0
    goals_conceded: int = 0
    clean_sheets: int = 0
    headed_goals: int = 0
    crosses_total: int = 0
    crosses_accurate: int = 0
    long_balls_total: int = 0
    long_balls_accurate: int = 0
    free_kick_goals: int = 0
    left_foot_shots: int = 0
    right_foot_shots: int = 0
    tackles_won: int = 0
    clearances: int = 0
    # Names of the fields above whose value is filler rather than a measurement.
    # A tuple, not a set: `json.dumps` raises on a set.
    unsupplied: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        # Coerce back to a tuple, or a JSON round-trip is silently unequal:
        # `("duels_total",) != ["duels_total"]`.
        self.unsupplied = tuple(self.unsupplied)


@dataclass
class Team:
    id: int
    name: str
    short_name: str = ""
    code: str = ""  # 3-letter abbreviation
    logo_url: str = ""
    country: str = ""
    color: str = ""  # Primary hex color (e.g. "C60000")
    alternate_color: str = ""  # Secondary hex color
    # The league a team comes from: "" for the NHL (and every league before
    # other leagues), else a provider name such as "liiga".
    league: str = ""
    # The code of the game slot this team takes, when it is not its own `code`.
    slot_code: str = ""
    city: str = ""
    nickname: str = ""
    arena: str = ""


@dataclass
class TeamRoster:
    team: Team
    players: list[Player] = field(default_factory=list)
    player_stats: dict[int, PlayerStats] = field(default_factory=dict)
    loading: bool = False  # True while squad is still being fetched
    error: str = ""  # Non-empty if this team's squad fetch failed
    # Provider-shaped data that the flat per-player PlayerStats cannot hold.
    # Only the patcher that put a key here reads it back.
    extra: dict[str, Any] = field(default_factory=dict)


@dataclass
class LeagueData:
    league: League
    teams: list[TeamRoster] = field(default_factory=list)
