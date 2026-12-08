"""Data models and the fixed layout of the Winning Run cartridge.

Offsets are into the headerless image; `rom_reader.header_size` adds a copier
header. Everything here was read off the retail dump (see the design note in
`docs/superpowers/specs/2026-12-01-kgj-winning-run-design.md`).
"""

from __future__ import annotations

from dataclasses import dataclass, field

TEAM_COUNT = 34
CLUB_SLOTS = 28
NL_ALL_STARS = 28
AL_ALL_STARS = 29
TAMPA_BAY = 30
ARIZONA = 31
#: The slots a modern MLB league fills, in the order `analyze_rom` lists them.
ANALYZED_SLOTS = (*range(CLUB_SLOTS), TAMPA_BAY, ARIZONA)

BATTERS_PER_TEAM = 15
PITCHERS_PER_TEAM = 10
STARTERS_PER_TEAM = 5
BATTER_LENGTH = 36
PITCHER_LENGTH = 41
NAME_LENGTH = 15

BATTERS_AT = 0x40000
PITCHERS_AT = 0x447B8
ABBREVIATIONS_AT = 0x340CE
NICKNAMES_AT = (0x34683, 0x347DC, 0x348F6)
HEADER_TITLE = b"WINNING RUN BASEBALL"
ROM_SIZE = 0x400000
GROWN_SIZE = 0x800000

WR_TEAM_ORDER: tuple[str, ...] = (
    "Rockies", "Dodgers", "Padres", "Giants",
    "Reds", "Cubs", "Astros", "Pirates", "Cardinals",
    "Braves", "Marlins", "Expos", "Mets", "Phillies",
    "Angels", "Athletics", "Mariners", "Rangers",
    "White Sox", "Indians", "Royals", "Brewers", "Twins",
    "Orioles", "Red Sox", "Tigers", "Yankees", "Blue Jays",
    "NL All-Stars", "AL All-Stars", "Devil Rays", "Diamondbacks", "Nintendo", "Nintendo 64",
)  # fmt: skip

#: Today's ESPN abbreviations to the slot holding that franchise. Houston and
#: Milwaukee sit in the league they played in 1996; Tampa Bay and Arizona take
#: the two expansion slots past the All-Stars.
MODERN_MLB_TO_WR: dict[str, int] = {
    "COL": 0, "LAD": 1, "SD": 2, "SF": 3,
    "CIN": 4, "CHC": 5, "MIL": 6, "PIT": 7, "STL": 8,
    "ATL": 9, "MIA": 10, "WSH": 11, "NYM": 12, "PHI": 13,
    "LAA": 14, "OAK": 15, "ATH": 15, "SEA": 16, "TEX": 17,
    "CWS": 18, "CHW": 18, "CLE": 19, "KC": 20, "HOU": 21, "MIN": 22,
    "BAL": 23, "BOS": 24, "DET": 25, "NYY": 26, "TOR": 27,
    "TB": 30, "ARI": 31, "AZ": 31,
}  # fmt: skip

#: The low nibble of a batter's first byte after the name, as the Line Up card
#: labels them (LF by elimination).
POSITION_CODES = {"DH": 0, "1B": 2, "2B": 3, "3B": 4, "C": 5, "SS": 6, "CF": 7, "LF": 8, "RF": 9}
#: Its high nibble.
BATS_CODES = {"R": 0, "L": 4, "S": 8}
#: A pitcher's first byte after the name: losses in the low nibble, then the
#: throwing hand and (by correlation with it on the retail dump) the batting hand.
THROWS_LEFT = 0x40
PITCHER_BATS_LEFT = 0x80
RELIEVER = 0x80
#: The pitcher card's "Special" pitch by the code the record stores. Codes
#: 0-3 show no name; 11 and up read past the table.
SPECIAL_PITCHES = {
    4: "Slider",
    5: "Super Curve",
    6: "Super Fast",
    7: "Change Up",
    8: "Ultra Curve",
    9: "Knuckle Ball",
    10: "Screw Ball",
}


def is_al(slot: int) -> bool:
    return 14 <= slot <= 27 or slot in (AL_ALL_STARS, TAMPA_BAY)


@dataclass
class WRBatterRatings:
    """The six nibbles of r1..r3, as the player card's bars read them: Hit Vs
    L, Hit Vs R, Power, Speed, then Fielding in r3's high nibble and Arm in its
    low one (probe records on the retail cartridge, 2026-12-02)."""

    hit_l: int
    hit_r: int
    power: int
    speed: int
    arm: int
    fielding: int


@dataclass
class WRPitcherRatings:
    """The six nibbles of r1..r3 as the pitcher card's bars read them: r1 is
    Velocity then Control, r2 Stamina then a nibble no bar shows and every
    cartridge record leaves 0 (`spare`), r3 Fielding then Throw."""

    stamina: int
    control: int
    velocity: int
    spare: int
    fielding: int
    throw: int


@dataclass
class WRBatter:
    name: str
    position: str
    bats: str
    games: int
    at_bats: int
    runs: int
    hits: int
    doubles: int
    triples: int
    home_runs: int
    rbi: int
    walks: int
    steals: int
    avg: int
    slg: int
    ratings: WRBatterRatings
    look: int = 0
    player_id: int = 0
    photo_url: str = ""


@dataclass
class WRPitcher:
    name: str
    throws: str
    wins: int
    losses: int
    saves: int
    games: int
    innings: int
    hits: int
    runs: int
    walks: int
    strikeouts: int
    #: The card's ERA, BR/9 and SO/9 in hundredths; each is stored as a
    #: hundredths byte followed by an integer byte, not computed.
    era: int
    br9: int
    so9: int
    #: The pitch the card names "Special", a `SPECIAL_PITCHES` code.
    special: int
    ratings: WRPitcherRatings
    look: int = 0
    player_id: int = 0
    photo_url: str = ""
    reliever: bool = False


@dataclass
class WRTeamRecord:
    index: int
    name: str
    batters: list[WRBatter | None]
    pitchers: list[WRPitcher | None]
    city: str = ""
    nickname: str = ""
    code: str = ""
    colors: tuple[tuple[int, int, int], ...] = ()
    team_id: int | None = None
    logo_url: str = ""
    #: Another league's provider name for its club; empty for an MLB club.
    league: str = ""


@dataclass
class WRRomInfo:
    path: str
    size: int
    is_valid: bool
    has_header: bool
    grown: bool
    first_players: list[str] = field(default_factory=list)
