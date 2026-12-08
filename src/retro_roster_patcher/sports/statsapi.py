"""MLB's StatsAPI (statsapi.mlb.com/api/v1) for the minors and the Mexican League.

A club answers the calls the baseball patchers make of ESPN
(`get_baseball_squad`, `get_baseball_athlete_stats`, ...), keyed by StatsAPI
ids and in ESPN's stat keys, so a patcher reads a league club the way it reads
an MLB one. The squad is everyone who played for the club in the season (the
full-season roster: the active one is empty out of season), and loading it
loads the club's season lines too.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from .leagues import LeagueClient, _float, need
from .models import Player, Team

API = "https://statsapi.mlb.com/api/v1"
SPORTS = {"aaa": 11, "aa": 12, "a+": 13, "a": 14, "lmb": 23}
#: sportId 23 also holds the independent leagues.
LMB_LEAGUE = "Mexican League"
#: StatsAPI's abbreviation of an MLB club -> ESPN's, where they differ.
ESPN_CODE = {"AZ": "ARI", "CWS": "CHW"}
LOGO = "https://midfield.mlbstatic.com/v1/team/{id}/spots/256"
PHOTO = (
    "https://img.mlbstatic.com/mlb-photos/image/upload/w_213,q_auto:best"
    "/v1/people/{id}/headshot/milb/current"
)

#: StatsAPI stat -> (ESPN abbreviation, ESPN name); "" where ESPN has none.
BATTING = {
    "gamesPlayed": ("GP", "gamesPlayed"),
    "plateAppearances": ("PA", "plateAppearances"),
    "atBats": ("AB", "atBats"),
    "runs": ("R", "runs"),
    "hits": ("H", "hits"),
    "doubles": ("2B", "doubles"),
    "triples": ("3B", "triples"),
    "homeRuns": ("HR", "homeRuns"),
    "rbi": ("RBI", "RBIs"),
    "baseOnBalls": ("BB", "walks"),
    "intentionalWalks": ("IBB", "intentionalWalks"),
    "strikeOuts": ("SO", "strikeouts"),
    "hitByPitch": ("HBP", "hitByPitch"),
    "stolenBases": ("SB", "stolenBases"),
    "caughtStealing": ("CS", "caughtStealing"),
    "sacBunts": ("SH", "sacHits"),
    "sacFlies": ("SF", "sacFlies"),
    "totalBases": ("TB", "totalBases"),
    "groundOuts": ("GO", "groundBalls"),
    "airOuts": ("FO", "flyBalls"),
    "groundIntoDoublePlay": ("GIDP", ""),
    "leftOnBase": ("LOB", "runnersLeftOnBase"),
    "numberOfPitches": ("P", "pitches"),
    "avg": ("AVG", "avg"),
    "obp": ("OBP", "onBasePct"),
    "slg": ("SLG", "slugAvg"),
    "ops": ("OPS", ""),
    "babip": ("BIPA", ""),
}
PITCHING = {
    "gamesPlayed": ("GP", "gamesPlayed"),
    "gamesStarted": ("GS", "gamesStarted"),
    "wins": ("W", "wins"),
    "losses": ("L", "losses"),
    "saves": ("SV", "saves"),
    "saveOpportunities": ("SVOP", "saveOpportunities"),
    "holds": ("HLD", "holds"),
    "blownSaves": ("BLSV", "blownSaves"),
    "gamesFinished": ("FIN", "finishes"),
    "completeGames": ("CG", "completeGames"),
    "shutouts": ("SHO", "shutouts"),
    "inningsPitched": ("IP", "innings"),
    "battersFaced": ("TBF", "battersFaced"),
    "hits": ("H", "hits"),
    "doubles": ("2B", "doubles"),
    "triples": ("3B", "triples"),
    "runs": ("R", "runs"),
    "earnedRuns": ("ER", "earnedRuns"),
    "homeRuns": ("HR", "homeRuns"),
    "baseOnBalls": ("BB", "walks"),
    "intentionalWalks": ("IBB", "intentionalWalks"),
    "strikeOuts": ("K", "strikeouts"),
    "hitBatsmen": ("BH", "battersHit"),
    "wildPitches": ("WP", "wildPitches"),
    "balks": ("BK", "balks"),
    "pickoffs": ("POA", "pickoffAttempts"),
    "groundOuts": ("GB", "groundBalls"),
    "airOuts": ("FB", "flyBalls"),
    "numberOfPitches": ("P", "pitches"),
    "strikes": ("S", "strikes"),
    "inheritedRunners": ("IR", "inheritedRunners"),
    "inheritedRunnersScored": ("IRS", "inheritedRunnersScored"),
    "era": ("ERA", ""),
    "whip": ("WHIP", ""),
    "avg": ("OBA", "opponentAvg"),
    "obp": ("OOBP", "opponentOnBasePct"),
    "slg": ("OSLUG", "opponentSlugAvg"),
    "ops": ("OOPS", "opponentOPS"),
}
FIELDING = {
    "gamesPlayed": ("GP", "gamesPlayed"),
    "gamesStarted": ("GS", "gamesStarted"),
    "putOuts": ("PO", "putouts"),
    "assists": ("A", "assists"),
    "errors": ("E", "errors"),
    "chances": ("TC", "totalChances"),
    "doublePlays": ("DP", "doublePlays"),
}
#: A split's line under ESPN's split keys.
SPLIT = {
    "atBats": "AB",
    "runs": "R",
    "hits": "H",
    "doubles": "2B",
    "triples": "3B",
    "homeRuns": "HR",
    "rbi": "RBI",
    "baseOnBalls": "BB",
    "hitByPitch": "HBP",
    "strikeOuts": "SO",
    "stolenBases": "SB",
    "caughtStealing": "CS",
    "avg": "AVG",
    "obp": "OBP",
    "slg": "SLG",
    "ops": "OPS",
}
SPLIT_LABELS = {"vl": "vs. Left", "vr": "vs. Right"}


def innings(value: Any) -> float:
    """`"57.2"` (57 innings and 2 outs) -> 57.667."""
    whole, _, outs = str(value or "0").partition(".")
    return _float(whole) + _float(outs or 0) / 3


def espn_line(stat: dict[str, Any], keys: dict[str, tuple[str, str]]) -> dict[str, float]:
    line: dict[str, float] = {}
    for source, (abbrev, name) in keys.items():
        if source not in stat:
            continue
        value = innings(stat[source]) if source == "inningsPitched" else _float(stat[source])
        line[abbrev] = value
        if name:
            line[name] = value
    return line


def _add(total: dict[str, float], line: dict[str, float]) -> None:
    for key, value in line.items():
        total[key] = total.get(key, 0.0) + value


class StatsApiClient(LeagueClient):
    def __init__(
        self,
        league: str,
        cache_dir: str,
        on_status: Callable[[str], None] | None = None,
        transport: Any = None,
    ) -> None:
        if league not in SPORTS:
            raise ValueError(f"No StatsAPI league {league!r}")
        self.league = league
        self.sport = SPORTS[league]
        super().__init__(cache_dir, on_status, transport)
        # Each club's own lines and splits by player: a man traded inside the
        # league has a line at each club, and reads the one of the club whose
        # squad was asked for last.
        self._loaded: dict[int, tuple[dict, dict]] = {}
        self._lines: dict[int, dict[str, dict[str, float]]] = {}
        self._splits: dict[int, dict[str, dict[str, float]]] = {}
        self._squads: dict[int, list[Player]] = {}

    def _parents(self, season: int) -> dict[int, str]:
        url = f"{API}/teams?sportId=1&season={season}"
        return {
            int(t["id"]): ESPN_CODE.get(t["abbreviation"], t["abbreviation"])
            for t in need(self.get(url), url, "teams")
            if t.get("id") and t.get("abbreviation")
        }

    def teams(self, season: int) -> list[Team]:
        url = f"{API}/teams?sportId={self.sport}&season={season}"
        rows = need(self.get(url), url, "teams")
        if self.league == "lmb":
            rows = [t for t in rows if (t.get("league") or {}).get("name") == LMB_LEAGUE]
        parents = self._parents(season) if self.league != "lmb" else {}
        teams = []
        for row in rows:
            team_id = int(need(row, url, "id"))
            name = str(need(row, url, "name"))
            teams.append(
                Team(
                    id=team_id,
                    name=name,
                    short_name=str(row.get("shortName") or name)[:12],
                    code=str(row.get("abbreviation") or name[:3]).upper(),
                    logo_url=LOGO.format(id=team_id),
                    league=self.league,
                    slot_code=parents.get(int(row.get("parentOrgId") or 0), ""),
                    city=str(row.get("locationName") or ""),
                    nickname=str(row.get("teamName") or ""),
                )
            )
        if not teams and self.on_status is not None:
            self.on_status(f"{self.league.upper()} {season}: no clubs yet")
        return sorted(teams, key=lambda t: t.name)

    def _stats(self, team_id: int, season: int, kind: str, group: str) -> list[dict[str, Any]]:
        extra = "&sitCodes=vl,vr" if kind == "statSplits" else ""
        url = (
            f"{API}/stats?stats={kind}{extra}&group={group}&season={season}"
            f"&sportId={self.sport}&teamId={team_id}&playerPool=All&limit=1000"
        )
        stats = need(self.get(url), url, "stats")
        return list(stats[0].get("splits") or []) if stats else []

    def _load(self, team_id: int, season: int) -> None:
        self._lines, self._splits = {}, {}
        self._loaded[team_id] = (self._lines, self._splits)
        for group, keys in (("hitting", BATTING), ("pitching", PITCHING)):
            category = "batting" if group == "hitting" else "pitching"
            for row in self._stats(team_id, season, "season", group):
                pid = int(row["player"]["id"])
                self._lines.setdefault(pid, {})[category] = espn_line(row["stat"], keys)
        # A pitcher's splits are the batters' he faced; anyone who bats, his own.
        for group in ("hitting", "pitching"):
            for row in self._stats(team_id, season, "statSplits", group):
                label = SPLIT_LABELS.get((row.get("split") or {}).get("code", ""))
                if label and (group == "hitting") != self._pitches(int(row["player"]["id"])):
                    line = {SPLIT[k]: _float(v) for k, v in row["stat"].items() if k in SPLIT}
                    self._splits.setdefault(int(row["player"]["id"]), {})[label] = line
        for row in self._stats(team_id, season, "season", "fielding"):
            pid = int(row["player"]["id"])
            _add(
                self._lines.setdefault(pid, {}).setdefault("fielding", {}),
                espn_line(row["stat"], FIELDING),
            )
            position = str((row.get("position") or {}).get("abbreviation") or "")
            if position:
                # ESPN counts at-bats at a position; games at it stand in.
                games = _float(row["stat"].get("gamesPlayed"))
                self._splits.setdefault(pid, {})[f"As {position}"] = {"AB": games}

    def _pitches(self, pid: int) -> bool:
        lines = self._lines.get(pid, {})
        return "pitching" in lines and "batting" not in lines

    def get_baseball_squad(self, team_id: int, season: int | None = None) -> list[Player]:
        if team_id in self._squads:
            self._lines, self._splits = self._loaded[team_id]
            return self._squads[team_id]
        year = int(season or 0)
        url = f"{API}/teams/{team_id}/roster?rosterType=fullSeason&season={year}&hydrate=person"
        rows = need(self.get(url), url, "roster")
        self._load(team_id, year)
        players = []
        for row in rows:
            person = need(row, url, "person")
            pid = int(need(person, url, "id"))
            position = str((row.get("position") or {}).get("abbreviation") or "")
            pitching = self._lines.get(pid, {}).get("pitching", {})
            if position in ("P", "TWP") or (position == "" and pitching):
                started = pitching.get("GS", 0.0) * 2 >= max(pitching.get("GP", 0.0), 1.0)
                position = "SP" if started else "RP"
            elif position in ("OF", "IF", ""):
                position = self._position(pid) or position or "OF"
            players.append(
                Player(
                    id=pid,
                    name=str(person.get("fullName") or ""),
                    first_name=str(person.get("useName") or person.get("firstName") or ""),
                    last_name=str(person.get("lastName") or ""),
                    nationality=str(person.get("birthCountry") or ""),
                    position=position,
                    number=int(n) if (n := str(row.get("jerseyNumber") or "")).isdigit() else None,
                    photo_url=PHOTO.format(id=pid),
                    birth_date=str(person.get("birthDate") or "")[:10],
                    birth_city=str(person.get("birthCity") or ""),
                    weight=_float(person.get("weight")),
                    handedness=str((person.get("pitchHand") or {}).get("code") or ""),
                    bats=str((person.get("batSide") or {}).get("code") or ""),
                    height=_height(person.get("height")),
                    age=int(person.get("currentAge") or 0),
                )
            )
        self._squads[team_id] = players
        return players

    def _position(self, pid: int) -> str:
        games = {
            k[3:]: v["AB"] for k, v in self._splits.get(pid, {}).items() if k.startswith("As ")
        }
        return max(games, key=lambda k: games[k]) if games else ""

    def get_baseball_athlete_stats(self, athlete_id: int, season: int) -> dict[str, dict]:
        return self._lines.get(athlete_id, {})

    def get_baseball_splits(self, athlete_id: int, season: int) -> dict[str, dict[str, float]]:
        return self._splits.get(athlete_id, {})

    def get_baseball_career(self, athlete_id: int, season: int) -> dict[str, dict]:
        return {}

    def get_baseball_lineup(self, team_id: int, season: int, today: Any = None) -> list[dict]:
        return []

    def get_baseball_team_leaders(self, team_id: int, season: int = 0) -> dict:
        from .espn import season_line

        out = {}
        for player in self.get_baseball_squad(team_id, season):
            cats = self.get_baseball_athlete_stats(player.id, season)
            pitcher = player.position in ("P", "SP", "RP")
            line = season_line(cats, self.get_baseball_splits(player.id, season), {}, pitcher)
            if line:
                out[str(player.id)] = line
        return out


def _height(value: Any) -> float:
    """`6' 2"` -> 74."""
    feet, _, rest = str(value or "").partition("'")
    return _float(feet) * 12 + _float(rest.strip().rstrip('"')) if feet.strip().isdigit() else 0.0
