"""The HockeyTech feeds the AHL, OHL, WHL, QMJHL and ECHL sites read.

The keys are the public client keys each league's site ships in its pages.
"""

from __future__ import annotations

from typing import Any
from urllib.parse import urlencode

from ..core.errors import ApiError
from .leagues import LeagueClient, goalie_line, inches, need, skater_line, split_forwards
from .models import Player, Team

FEED = "https://lscluster.hockeytech.com/feed/index.php"
#: League -> (client code, key).
LEAGUES = {
    "ahl": ("ahl", "50c2cd9b5e18e390"),
    "ohl": ("ohl", "f1aa699db3d81487"),
    "whl": ("whl", "41b145a848f4bd67"),
    "qmjhl": ("lhjmq", "f322673b6bcae299"),
    "echl": ("echl", "2c2b89ea7345cae8"),
}
#: AHL club -> its NHL parent (NHL API codes), 2026-27. One each: 32 for 32.
AHL_PARENTS = {
    "ABB": "VAN",
    "BAK": "EDM",
    "BEL": "OTT",
    "CGY": "CGY",
    "CLT": "FLA",
    "CHI": "CAR",
    "CLE": "CBJ",
    "CV": "SEA",
    "COL": "COL",
    "GR": "DET",
    "HAM": "NYI",
    "HFD": "NYR",
    "HSK": "VGK",
    "HER": "WSH",
    "IA": "MIN",
    "LAV": "MTL",
    "LV": "PHI",
    "MB": "WPG",
    "MIL": "NSH",
    "ONT": "LAK",
    "PRO": "BOS",
    "ROC": "BUF",
    "RFD": "CHI",
    "SD": "ANA",
    "SJ": "SJS",
    "SPR": "STL",
    "SYR": "TBL",
    "TEX": "DAL",
    "TOR": "TOR",
    "TUC": "UTA",
    "UTC": "NJD",
    "WBS": "PIT",
}


class HockeyTechClient(LeagueClient):
    def __init__(self, league: str, cache_dir: str, on_status=None, transport=None) -> None:
        if league not in LEAGUES:
            raise ValueError(f"Not a HockeyTech league: {league!r}")
        super().__init__(cache_dir, on_status, transport)
        self.league = league
        self.client_code, self.key = LEAGUES[league]

    def _url(self, **params: Any) -> str:
        query = {**params, "key": self.key, "client_code": self.client_code}
        return f"{FEED}?{urlencode({'fmt': 'json', 'lang': 'en', **query})}"

    def season_id(self, season: int) -> str:
        url = self._url(feed="modulekit", view="seasons")
        label = f"{season}-{(season + 1) % 100:02d} Regular Season"
        for row in need(self.get(url), url, "SiteKit", "Seasons"):
            # The WHL writes "2026 - 27 Regular Season", the QMJHL "2026-27 | Regular Season".
            name = " ".join(str(row.get("season_name", "")).replace(" - ", "-").split(" | "))
            if name.startswith(label):
                return str(row["season_id"])
        raise ApiError(f"The {self.league.upper()} has no {label} at {url}")

    def _teams(self, season: int) -> tuple[list[dict[str, Any]], str]:
        url = self._url(feed="modulekit", view="teamsbyseason", season_id=self.season_id(season))
        kit = need(self.get(url), url, "SiteKit")
        return need(kit, url, "Teamsbyseason"), str(need(kit, url, "Parameters", "league_id"))

    def teams(self, season: int) -> list[Team]:
        rows, _ = self._teams(season)
        parents = AHL_PARENTS if self.league == "ahl" else {}
        return [
            Team(
                id=int(row["id"]),
                name=str(row.get("name", "")),
                short_name=str(row.get("nickname", ""))[:12],
                code=str(row.get("code", "")),
                logo_url=str(row.get("team_logo_url", "")),
                league=self.league,
                slot_code=parents.get(str(row.get("code", "")), ""),
                city=str(row.get("city", "")),
                nickname=str(row.get("nickname", "")),
            )
            for row in rows
        ]

    def squad(self, team: Team, season: int) -> list[Player]:
        url = self._url(
            feed="modulekit", view="roster", team_id=team.id, season_id=self.season_id(season)
        )
        players = []
        for row in need(self.get(url), url, "SiteKit", "Roster"):
            # The list ends with the staff, in a list of its own.
            if not isinstance(row, dict) or not row.get("player_id"):
                continue
            number = str(row.get("tp_jersey_number", "")).strip()
            players.append(
                Player(
                    id=int(row["player_id"]),
                    name=f"{row.get('first_name', '')} {row.get('last_name', '')}".strip(),
                    first_name=str(row.get("first_name", "")),
                    last_name=str(row.get("last_name", "")),
                    position=str(row.get("position", "")),
                    number=int(number) if number.isdigit() else None,
                    photo_url=str(row.get("player_image", "")),
                    birth_date=str(row.get("rawbirthdate", "") or row.get("birthdate", ""))[:10],
                    weight=float(row["weight"]) if str(row.get("weight", "")).isdigit() else 0.0,
                    height=inches(str(row.get("height", ""))),
                    handedness=str(row.get("shoots", "") or row.get("catches", "")),
                )
            )
        if any(p.position == "F" for p in players):
            lines = self.leaders(team, season)
            split_forwards(
                players,
                {
                    p.id: lines.get(str(p.id), {}).get("A", 0)
                    / (lines.get(str(p.id), {}).get("GP") or 1)
                    for p in players
                },
            )
        return players

    def leaders(self, team: Team, season: int) -> dict[str, dict[str, Any]]:
        _, league_id = self._teams(season)
        lines: dict[str, dict[str, Any]] = {}
        for position in ("skaters", "goalies"):
            url = self._url(
                feed="statviewfeed",
                view="players",
                season=self.season_id(season),
                team=team.id,
                position=position,
                statsType="standard",
                qualified="all",
                league_id=league_id,
                limit=500,
            )
            data = self.get(url, jsonp=True)
            if not isinstance(data, list) or not data:
                raise ApiError(f"Unexpected response from {url}: not a list")
            for section in need(data[0], url, "sections"):
                for item in section.get("data", []):
                    row = item.get("row", {})
                    if position == "skaters":
                        line = skater_line(
                            row.get("games_played"),
                            row.get("goals"),
                            row.get("assists"),
                            row.get("plus_minus"),
                            row.get("penalty_minutes"),
                            row.get("shots"),
                        )
                    else:
                        line = goalie_line(
                            row.get("games_played"),
                            row.get("wins"),
                            row.get("losses"),
                            row.get("goals_against_average"),
                            row.get("save_percentage"),
                            row.get("shutouts"),
                            row.get("saves"),
                            row.get("goals_against"),
                        )
                    lines[str(row.get("player_id", ""))] = line
        lines.pop("", None)
        return lines
