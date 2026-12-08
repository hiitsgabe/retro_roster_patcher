"""NPB's English pages (npb.jp/bis/eng).

A club's squad is everyone on its batting and pitching pages for the season;
its roster page (today's) gives each man's id, number, birth date, size and
hands. A club answers the ESPN baseball calls a patcher makes, as the StatsAPI
client's do. The pages give no fielding positions and no games started, so a
pitcher who averages three innings a game starts, and each fielder takes a
position of his group (catcher, infielder, outfielder) by his hitting.
"""

from __future__ import annotations

import re
import zlib
from collections.abc import Callable
from datetime import datetime
from html.parser import HTMLParser
from typing import Any

from ..core.errors import ApiError
from .leagues import LeagueClient, _float
from .models import Player, Team
from .statsapi import innings

SITE = "https://npb.jp/bis/eng"
LOGO = "https://p.npb.jp/img/common/logo/{season}/logo_{page}_l.gif"
PHOTO = "https://p.npb.jp/players_photo/{season}/180/{page}/{number:03d}_{id}.jpg"
CM, KG = 1 / 2.54, 2.20462
#: page code -> (code, name before the nickname, nickname, full name). Japanese
#: clubs go by their owner's name, not a city: two are Tokyo's.
CLUBS = {
    "g": ("YOM", "Yomiuri", "Giants", "Yomiuri Giants"),
    "t": ("HAN", "Hanshin", "Tigers", "Hanshin Tigers"),
    "db": ("DEN", "DeNA", "BayStars", "Yokohama DeNA BayStars"),
    "c": ("HIR", "Hiroshima", "Carp", "Hiroshima Toyo Carp"),
    "s": ("YAK", "Yakult", "Swallows", "Tokyo Yakult Swallows"),
    "d": ("CHU", "Chunichi", "Dragons", "Chunichi Dragons"),
    "h": ("SOF", "SoftBank", "Hawks", "Fukuoka SoftBank Hawks"),
    "f": ("NIP", "Nippon-Ham", "Fighters", "Hokkaido Nippon-Ham Fighters"),
    "m": ("LOT", "Lotte", "Marines", "Chiba Lotte Marines"),
    "e": ("RAK", "Rakuten", "Eagles", "Tohoku Rakuten Golden Eagles"),
    "b": ("ORX", "Orix", "Buffaloes", "Orix Buffaloes"),
    "l": ("SEI", "Seibu", "Lions", "Saitama Seibu Lions"),
}
PAGES = list(CLUBS)
TEAM_ID_BASE = 900000

#: The pages' columns -> (ESPN abbreviation, ESPN name).
BATTING = {
    "G": ("GP", "gamesPlayed"),
    "PA": ("PA", "plateAppearances"),
    "AB": ("AB", "atBats"),
    "R": ("R", "runs"),
    "H": ("H", "hits"),
    "2B": ("2B", "doubles"),
    "3B": ("3B", "triples"),
    "HR": ("HR", "homeRuns"),
    "TB": ("TB", "totalBases"),
    "RBI": ("RBI", "RBIs"),
    "SB": ("SB", "stolenBases"),
    "CS": ("CS", "caughtStealing"),
    "SH": ("SH", "sacHits"),
    "SF": ("SF", "sacFlies"),
    "BB": ("BB", "walks"),
    "IBB": ("IBB", "intentionalWalks"),
    "HP": ("HBP", "hitByPitch"),
    "SO": ("SO", "strikeouts"),
    "GDP": ("GIDP", ""),
    "AVG": ("AVG", "avg"),
    "SLG": ("SLG", "slugAvg"),
    "OBP": ("OBP", "onBasePct"),
}
PITCHING = {
    "G": ("GP", "gamesPlayed"),
    "W": ("W", "wins"),
    "L": ("L", "losses"),
    "SV": ("SV", "saves"),
    "HLD": ("HLD", "holds"),
    "CG": ("CG", "completeGames"),
    "SHO": ("SHO", "shutouts"),
    "BF": ("TBF", "battersFaced"),
    "IP": ("IP", "innings"),
    "H": ("H", "hits"),
    "HR": ("HR", "homeRuns"),
    "BB": ("BB", "walks"),
    "IBB": ("IBB", "intentionalWalks"),
    "HB": ("BH", "battersHit"),
    "SO": ("K", "strikeouts"),
    "WP": ("WP", "wildPitches"),
    "BK": ("BK", "balks"),
    "R": ("R", "runs"),
    "ER": ("ER", "earnedRuns"),
    "ERA": ("ERA", ""),
}
SPLIT_KEYS = "AB R H 2B 3B HR RBI BB HBP SO SB CS AVG OBP SLG".split()
#: The pages give no splits: a season's counts go to each hand in the share of
#: plate appearances a batter usually gets against it, its rates to both.
LEFT_SHARE = 0.28
RATES = ("AVG", "OBP", "SLG")
INFIELD = ("1B", "3B", "SS", "2B")
OUTFIELD = ("CF", "RF", "LF")


class _Rows(HTMLParser):
    """Every table row's cells' text, `<th>` and `<td>` alike."""

    def __init__(self) -> None:
        super().__init__()
        self.rows: list[list[str]] = []
        self.links: dict[str, str] = {}
        self._cell: list[str] | None = None
        self._href = ""

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "tr":
            self.rows.append([])
        elif tag in ("td", "th"):
            self._cell = []
        elif tag == "a":
            self._href = dict(attrs).get("href") or ""

    def handle_endtag(self, tag: str) -> None:
        if tag in ("td", "th") and self._cell is not None and self.rows:
            self.rows[-1].append("".join(self._cell).strip())
            self._cell = None
        elif tag == "a":
            self._href = ""

    def handle_data(self, data: str) -> None:
        if self._cell is not None:
            self._cell.append(data)
            if self._href and data.strip():
                self.links[data.strip()] = self._href


def _parse(page: str) -> _Rows:
    rows = _Rows()
    rows.feed(page)
    return rows


def stat_rows(page: str) -> dict[str, dict[str, float]]:
    """A team stats page as `{"Surname, Given": {column: value}}`; a left-handed
    or switch hitter's mark (`*`, `+`) is not part of his name. The 2026 pages
    put the mark in the name's cell, earlier ones in a cell of its own."""
    rows = [[c for c in row if c not in ("*", "+", "")] for row in _parse(page).rows]
    header = next((r for r in rows if r and r[0] in ("Player", "Pitcher")), None)
    if header is None:
        return {}
    columns = header[1:]
    out = {}
    for cells in rows:
        if cells is header or len(cells) != len(columns) + 1 or "," not in cells[0]:
            continue
        name = cells[0].lstrip("*+ ")
        figures = {}
        for column, value in zip(columns, cells[1:], strict=True):
            figures[column] = innings(value) if column == "IP" else _float(value)
        out[name] = figures
    return out


def espn_line(figures: dict[str, float], keys: dict[str, tuple[str, str]]) -> dict[str, float]:
    line: dict[str, float] = {}
    for column, (abbrev, name) in keys.items():
        if column in figures:
            line[abbrev] = figures[column]
            if name:
                line[name] = figures[column]
    return line


def given_first(name: str) -> tuple[str, str]:
    """`"Okamoto, Kazuma"` -> `("Kazuma", "Okamoto")`."""
    last, _, first = name.partition(",")
    return first.strip(), last.strip()


def _born(text: str) -> str:
    for fmt in ("%b. %d, %Y", "%b %d, %Y", "%B %d, %Y"):
        try:
            return datetime.strptime(text.replace("Sept.", "Sep."), fmt).strftime("%Y-%m-%d")
        except ValueError:
            continue
    return ""


class NpbClient(LeagueClient):
    league = "npb"

    def __init__(
        self,
        cache_dir: str,
        on_status: Callable[[str], None] | None = None,
        transport: Any = None,
    ) -> None:
        super().__init__(cache_dir, on_status, transport)
        # Each club's own lines: a man traded inside the league is on two clubs'
        # pages and reads the line of the club whose squad was asked for last.
        self._loaded: dict[int, dict[int, dict[str, dict[str, float]]]] = {}
        self._lines: dict[int, dict[str, dict[str, float]]] = {}
        self._squads: dict[int, list[Player]] = {}

    def teams(self, season: int) -> list[Team]:
        return [
            Team(
                id=TEAM_ID_BASE + k,
                name=full,
                short_name=nickname,
                code=code,
                logo_url=LOGO.format(season=season, page=page),
                league=self.league,
                city=city,
                nickname=nickname,
            )
            for k, (page, (code, city, nickname, full)) in enumerate(CLUBS.items())
        ]

    def _page(self, url: str) -> str:
        try:
            return self.text(url)
        except ApiError as exc:
            if "HTTP 404" in str(exc):
                return ""
            raise

    def get_baseball_squad(self, team_id: int, season: int | None = None) -> list[Player]:
        if team_id in self._squads:
            self._lines = self._loaded.get(team_id, {})
            return self._squads[team_id]
        self._lines = self._loaded[team_id] = {}
        page, year = PAGES[team_id - TEAM_ID_BASE], int(season or 0)
        urls = [f"{SITE}/{year}/stats/idb1_{page}.html", f"{SITE}/{year}/stats/idp1_{page}.html"]
        pages = [self._page(url) for url in urls]
        if not any(pages):
            if self.on_status is not None:
                self.on_status(f"NPB {year}: no games yet")
            self._squads[team_id] = []
            return []
        batting, pitching = (stat_rows(p) for p in pages)
        if not batting and not pitching:
            raise ApiError(f"Unexpected response from {urls[0]}: no stats table")
        roster = self._roster(page)
        players = []
        for name in dict.fromkeys([*pitching, *batting]):
            info = roster.get(name, {})
            pid = int(info.get("id") or zlib.crc32(f"npb:{name}".encode()) & 0x7FFFFFFF)
            first, last = given_first(name)
            lines = {}
            if name in batting:
                lines["batting"] = espn_line(batting[name], BATTING)
            if name in pitching:
                lines["pitching"] = espn_line(pitching[name], PITCHING)
            self._lines[pid] = lines
            number = info.get("number")
            players.append(
                Player(
                    id=pid,
                    name=f"{first} {last}".strip(),
                    first_name=first,
                    last_name=last,
                    position=str(info.get("group") or ("P" if name in pitching else "")),
                    number=number,
                    photo_url=(
                        PHOTO.format(season=info["season"], page=page, number=number, id=pid)
                        if info.get("id") and number is not None
                        else ""
                    ),
                    birth_date=str(info.get("born") or ""),
                    weight=round(_float(info.get("kg")) * KG, 1),
                    height=round(_float(info.get("cm")) * CM, 1),
                    handedness=str(info.get("throws") or ""),
                    bats=str(info.get("bats") or ""),
                )
            )
        _positions(players, self._lines)
        self._squads[team_id] = players
        return players

    def _roster(self, page: str) -> dict[str, dict[str, Any]]:
        url = f"{SITE}/teams/rst_{page}.html"
        html = self._page(url)
        parsed = _parse(html)
        match = re.search(r"(\d{4}) Roster", html)
        season = int(match.group(1)) if match else 0
        groups = {"PITCHERS": "P", "CATCHERS": "C", "INFIELDERS": "IF", "OUTFIELDERS": "OF"}
        out: dict[str, dict[str, Any]] = {}
        group = ""
        for row in parsed.rows:
            if len(row) > 1 and row[0] == "No.":
                group = groups.get(row[1], "")
                continue
            if not group or len(row) < 7 or row[1] in out:
                continue
            link = re.search(r"/players/(\d+)\.html", parsed.links.get(row[1], ""))
            out[row[1]] = {
                "id": int(link.group(1)) if link else 0,
                "number": int(row[0]) if row[0].isdigit() else None,
                "group": group,
                "born": _born(row[2]),
                "cm": row[3],
                "kg": row[4],
                "throws": row[5][:1],
                "bats": {"S": "B"}.get(row[6][:1], row[6][:1]),
                "season": season,
            }
        return out

    def get_baseball_athlete_stats(self, athlete_id: int, season: int) -> dict[str, dict]:
        return self._lines.get(athlete_id, {})

    def get_baseball_splits(self, athlete_id: int, season: int) -> dict[str, dict[str, float]]:
        line = self._lines.get(athlete_id, {})
        own = line.get("batting") if "batting" in line and "pitching" not in line else None
        if own is None:
            return {}
        left = {
            k: own[k] if k in RATES else float(round(own[k] * LEFT_SHARE))
            for k in SPLIT_KEYS
            if k in own
        }
        right = {k: own[k] if k in RATES else own[k] - left[k] for k in left}
        return {"vs. Left": left, "vs. Right": right}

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


def _positions(players: list[Player], lines: dict[int, dict[str, dict[str, float]]]) -> None:
    """Turn each group (P, IF, OF; a man off the roster bats as an infielder)
    into a position: a pitcher averaging three innings a game starts; among
    infielders, the more home runs a plate appearance, the further from
    shortstop (1B, 3B, SS, 2B), and among outfielders the most steals a game
    play centre, the most home runs right."""
    for player in players:
        pitching = lines[player.id].get("pitching")
        if player.position == "P" or (pitching and "batting" not in lines[player.id]):
            games = max(pitching.get("GP", 0.0), 1.0) if pitching else 1.0
            player.position = "SP" if pitching and pitching.get("IP", 0.0) / games >= 3 else "RP"
    for group, order in (("IF", INFIELD), ("", INFIELD), ("OF", OUTFIELD)):
        men = [p for p in players if p.position == group]
        batting = {p.id: lines[p.id].get("batting", {}) for p in men}
        men.sort(key=lambda p: -batting[p.id].get("PA", 0.0))
        if group == "OF":
            ranked = sorted(men, key=lambda p: -_rate(batting[p.id], "SB", "GP"))
            centre = ranked[: max(1, len(men) // 3)]
            others = [p for p in men if p not in centre]
            others.sort(key=lambda p: -_rate(batting[p.id], "HR", "PA"))
            for p in centre:
                p.position = "CF"
            for k, p in enumerate(others):
                p.position = ("RF", "LF")[k % 2]
            continue
        for start in range(0, len(men), len(order)):
            block = sorted(
                men[start : start + len(order)], key=lambda p: -_rate(batting[p.id], "HR", "PA")
            )
            for p, position in zip(block, order, strict=False):
                p.position = position


def _rate(line: dict[str, float], count: str, per: str) -> float:
    return line.get(count, 0.0) / line[per] if line.get(per) else 0.0
