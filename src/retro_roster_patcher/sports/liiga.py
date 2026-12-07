"""The Liiga's own site API (liiga.fi/api/v2).

The Liiga names a season by the year it ends: 2026-27 is "2027". Its teams
list (`teams/info`) lags a season behind, so the clubs come from the season's
games, which also carry each one's logo and home rink.
"""

from __future__ import annotations

from collections import defaultdict
from typing import Any

from ..core.errors import ApiError
from ..core.text import to_ascii
from .leagues import LeagueClient, goalie_line, need, skater_line
from .models import Player, Team

API = "https://liiga.fi/api/v2"
CM, KG = 1 / 2.54, 2.20462
POSITIONS = {"GOALIE": "G", "DEFENSEMAN": "D"}
#: Codes whose letters fold into something they should not read as.
CODES = {"ÄSS": "ASA"}


def ascii_code(code: str) -> str:
    return CODES.get(code) or to_ascii(code).upper()


def _team_id(value: Any) -> int:
    """`"362185137:tappara"` (or the bare number) -> 362185137."""
    return int(str(value).partition(":")[0])


class LiigaClient(LeagueClient):
    league = "liiga"

    def _list(self, url: str) -> list[dict[str, Any]]:
        data = self.get(url)
        if not isinstance(data, list):
            raise ApiError(f"Unexpected response from {url}: not a list")
        return data

    def _stats(self, season: int, kind: str) -> list[dict[str, Any]]:
        year = season + 1
        return self._list(
            f"{API}/players/stats/summed/{year}/{year}/runkosarja/false"
            f"?team=&dataType={kind}&splitTeams=true"
        )

    def teams(self, season: int) -> list[Team]:
        url = f"{API}/games?tournament=runkosarja&season={season + 1}"
        codes = {
            row["teamId"]: row["teamShortName"]
            for row in self._stats(season, "basicStats")
            if row.get("teamId") and row.get("teamShortName")
        }
        teams: dict[int, Team] = {}
        for game in self._list(url):
            home, rink = need(game, url, "homeTeam"), game.get("iceRink") or {}
            team_id = _team_id(need(home, url, "teamId"))
            if team_id in teams:
                continue
            name = str(home.get("teamName", ""))
            teams[team_id] = Team(
                id=team_id,
                name=name,
                short_name=name[:12],
                code=ascii_code(codes.get(team_id, name[:3].upper())),
                logo_url=str((home.get("logos") or {}).get("lightBg") or ""),
                league=self.league,
                city=str(rink.get("city", "")).title(),
                nickname=name,
                arena=str(rink.get("name", "")),
            )
        return sorted(teams.values(), key=lambda t: t.name)

    def squad(self, team: Team, season: int) -> list[Player]:
        year = season + 1
        rows = [
            row
            for row in self._list(
                f"{API}/players/info?tournament=runkosarja&fromSeason={year}&toSeason={year}"
            )
            if _team_id(row.get("teamId", 0)) == team.id and not row.get("removed")
        ]
        contests: dict[int, float] = defaultdict(float)
        for row in self._stats(season, "basicStats"):
            if row.get("teamId") == team.id and row.get("games"):
                played = (row.get("contestWon") or 0) + (row.get("contestLost") or 0)
                contests[row["playerId"]] = played / row["games"]
        # The Liiga files every forward as a striker; the third of them who take
        # the most faceoffs play centre, and the rest the wing their hand suits.
        forwards = sorted(
            (r for r in rows if r.get("role") not in POSITIONS),
            key=lambda r: (r.get("roleCode") != "KP", -contests[r["id"]]),
        )
        centres = {r["id"] for r in forwards[: round(len(forwards) / 3)]}
        players = []
        for row in rows:
            hand = {"LEFT": "L", "RIGHT": "R"}.get(str(row.get("handedness")), "")
            position = POSITIONS.get(str(row.get("role")))
            if position is None:
                position = "C" if row["id"] in centres else "RW" if hand == "R" else "LW"
            players.append(
                Player(
                    id=int(row["id"]),
                    name=f"{row.get('firstName', '')} {row.get('lastName', '')}".strip(),
                    first_name=str(row.get("firstName", "")),
                    last_name=str(row.get("lastName", "")),
                    nationality=str(row.get("nationality") or ""),
                    position=position,
                    number=row.get("jersey"),
                    photo_url=str(row.get("pictureUrl") or ""),
                    birth_date=str(row.get("dateOfBirth") or "")[:10],
                    birth_city=str(row.get("placeOfBirth") or ""),
                    weight=round((row.get("weight") or 0) * KG, 1),
                    handedness=hand,
                    height=round((row.get("height") or 0) * CM, 1),
                )
            )
        return players

    def leaders(self, team: Team, season: int) -> dict[str, dict[str, Any]]:
        lines = {}
        for row in self._stats(season, "basicStats"):
            if row.get("teamId") == team.id:
                lines[str(row["playerId"])] = skater_line(
                    row.get("games"),
                    row.get("goals"),
                    row.get("assists"),
                    row.get("plusMinus"),
                    row.get("penaltyMinutes"),
                    row.get("shots"),
                    row.get("timeOnIceAvg"),
                )
        for row in self._stats(season, "basicStatsGk"):
            if row.get("teamId") == team.id:
                lines[str(row["playerId"])] = goalie_line(
                    row.get("games"),
                    row.get("gkWins"),
                    row.get("gkLosses"),
                    row.get("goalsAgainstAvg"),
                    row.get("savePercentage"),
                    row.get("shutOut"),
                    row.get("blockedOrSavedShots"),
                    row.get("goalsAgainst"),
                )
        return lines
