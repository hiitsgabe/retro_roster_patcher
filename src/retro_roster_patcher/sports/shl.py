"""The SHL's own site API (shl.se, the Sportality platform): the current
season only.

Its logos are SVG, which nothing here can draw, so each club's logo, city
and rink come from `CLUBS`, the badges TheSportsDB serves as PNG.
"""

from __future__ import annotations

import re
import zlib
from typing import Any

from ..core.errors import ApiError, CapabilityError
from .leagues import LeagueClient, goalie_line, need, skater_line
from .models import Player, Team

API = "https://www.shl.se/api"
SERIES = "qQ9-bb0bzEWUk"
BADGES = "https://r2.thesportsdb.com/images/media/team/badge/"
#: Club code -> (city, rink, logo), 2026-27.
CLUBS = {
    "BIF": ("Gävle", "Monitor ERP Arena", BADGES + "n7ngcn1700826181.png"),
    "DIF": ("Stockholm", "Hovet", BADGES + "eoxtmh1644937914.png"),
    "FBK": ("Karlstad", "Löfbergs Arena", BADGES + "svvxxu1421610693.png"),
    "FHC": ("Gothenburg", "Scandinavium", BADGES + "1zbgup1656774483.png"),
    "HV71": ("Jönköping", "Husqvarna Garden", BADGES + "k10ji41663411948.png"),
    "IFB": ("Umeå", "Winpos Arena", BADGES + "0yuhv71700826189.png"),
    "LHC": ("Linköping", "Saab Arena", BADGES + "330nt41783580950.png"),
    "LHF": ("Luleå", "Coop Norrbotten Arena", BADGES + "5l7gw41644937943.png"),
    "MIF": ("Malmö", "Malmö Arena", BADGES + "j8gnby1644937928.png"),
    "ÖRE": ("Örebro", "Behrn Arena", BADGES + "wqtspp1422389481.png"),
    "RBK": ("Ängelholm", "Catena Arena", BADGES + "5b0pij1644937975.png"),
    "SKE": ("Skellefteå", "Skellefteå Kraft Arena", BADGES + "rvqqtq1421696143.png"),
    "TIK": ("Timrå", "SCA Arena", BADGES + "48lnn71624589534.png"),
    "VLH": ("Växjö", "Vida Arena", BADGES + "5q04mx1644937962.png"),
}
POSITIONS = {"GK": "G", "D": "D", "CE": "C", "LW": "LW", "RW": "RW"}
CM, KG = 1 / 2.54, 2.20462


def _id(uuid: str) -> int:
    """A stable number for one of the SHL's string ids."""
    return zlib.crc32(uuid.encode())


class ShlClient(LeagueClient):
    league = "shl"

    def _ssgt(self, season: int) -> str:
        url = f"{API}/sports-v2/latest-ssgt/{SERIES}"
        data = self.get(url)
        names = " ".join(str(n.get("translation", "")) for n in need(data, url, "names"))
        found = re.search(r"(\d{4})/\d{4}", names)
        if found is None or int(found.group(1)) != season:
            raise CapabilityError(
                f"The SHL source serves the current season only ({names or 'unknown'})"
            )
        return str(need(data, url, "uuid"))

    def _stats(self, season: int, table: str) -> list[dict[str, Any]]:
        url = f"{API}/statistics-v2/stats-info/{table}?ssgtUuid={self._ssgt(season)}&count=500"
        data = self.get(url)
        if not isinstance(data, list) or not data:
            raise ApiError(f"Unexpected response from {url}: not a list")
        return list(need(data[0], url, "stats"))

    def _uuids(self, season: int) -> dict[int, dict[str, Any]]:
        url = f"{API}/sports-v2/all-teams/{self._ssgt(season)}"
        data = self.get(url)
        if not isinstance(data, list):
            raise ApiError(f"Unexpected response from {url}: not a list")
        return {_id(row["uuid"]): row for row in data}

    def teams(self, season: int) -> list[Team]:
        teams = []
        for team_id, row in self._uuids(season).items():
            names = row.get("teamNames") or {}
            code = str(names.get("code") or row.get("teamCode", ""))
            city, arena, logo = CLUBS.get(code, ("", "", ""))
            short = str(names.get("short", "")).strip()
            teams.append(
                Team(
                    id=team_id,
                    name=str(names.get("long", short)),
                    short_name=short[:12],
                    code=code,
                    logo_url=logo,
                    league=self.league,
                    city=city,
                    nickname=short,
                    arena=arena,
                )
            )
        return sorted(teams, key=lambda t: t.name)

    def _team_rows(self, team: Team, season: int, table: str) -> list[dict[str, Any]]:
        uuid = self._uuids(season)[team.id]["uuid"]
        return [
            r for r in self._stats(season, table) if (r.get("info") or {}).get("teamId") == uuid
        ]

    def squad(self, team: Team, season: int) -> list[Player]:
        uuid = self._uuids(season)[team.id]["uuid"]
        url = f"{API}/sports-v2/athletes/by-team-uuid/{uuid}"
        known = {
            r["info"]["uuid"]: r
            for r in self._team_rows(team, season, "players_summary")
            + self._team_rows(team, season, "goalkeepers_summary")
        }
        groups = self.get(url)
        if not isinstance(groups, list):
            raise ApiError(f"Unexpected response from {url}: not a list")
        rows = [(g.get("positionCode", ""), p) for g in groups for p in g.get("players", [])]

        # Most forwards are filed only as forwards: the third with the most assists
        # a game play centre, the rest the wing their hand suits.
        def assists(uuid: str) -> float:
            line = known.get(uuid, {})
            return (line.get("A") or 0) / (line.get("GP") or 1)

        forwards = sorted(
            (p for code, p in rows if code == "F"),
            key=lambda p: (
                known.get(p["uuid"], {}).get("info", {}).get("position") != "CE",
                -assists(p["uuid"]),
            ),
        )
        centres = {p["uuid"] for p in forwards[: round(len(forwards) / 3)]}
        players = []
        for k, (code, row) in enumerate(rows):
            info = known.get(row["uuid"], {}).get("info", {})
            hand = str(info.get("shoots", "")) if info.get("shoots") in ("L", "R") else ""
            position = POSITIONS.get(code)
            if position is None:
                if row["uuid"] in centres:
                    position = "C"
                else:
                    position = {"L": "LW", "R": "RW"}.get(hand, ("LW", "RW")[k % 2])
            players.append(
                Player(
                    id=_id(row["uuid"]),
                    name=str(row.get("fullName", "")),
                    first_name=str(row.get("firstName", "")),
                    last_name=str(row.get("lastName", "")),
                    nationality=str(row.get("nationality") or ""),
                    position=position,
                    number=row.get("jerseyNumber"),
                    photo_url=str((row.get("renderedLatestPortrait") or {}).get("url", "")),
                    birth_date=str(row.get("dateOfBirth") or "")[:10],
                    weight=round((row.get("weight") or 0) * KG, 1),
                    handedness=hand,
                    height=round((row.get("height") or 0) * CM, 1),
                )
            )
        return players

    def leaders(self, team: Team, season: int) -> dict[str, dict[str, Any]]:
        lines = {}
        for r in self._team_rows(team, season, "players_summary"):
            lines[str(_id(r["info"]["uuid"]))] = skater_line(
                r.get("GP"),
                r.get("G"),
                r.get("A"),
                r.get("PlusMinus"),
                r.get("PIM"),
                r.get("SOG"),
                r.get("TOI_GP"),
            )
        for r in self._team_rows(team, season, "goalkeepers_summary"):
            lines[str(_id(r["info"]["uuid"]))] = goalie_line(
                r.get("GPI"),
                r.get("W"),
                r.get("L"),
                r.get("GAA"),
                r.get("SVSPerc"),
                r.get("SO"),
                r.get("SVS"),
                r.get("GA"),
            )
        return lines
