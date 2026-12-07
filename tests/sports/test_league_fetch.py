"""`league_slots.fetch`: every club of the named leagues with its squad and lines."""

from retro_roster_patcher.core import league_slots


def test_fetch_gives_each_club_its_squad_and_lines(tmp_path, routed):
    # ESPN's season, as the NHL fill fetches it: 2027 is 2026-27, the Liiga's "2027".
    rosters = league_slots.fetch(["liiga"], 2027, str(tmp_path), transport=routed)
    by_name = {r.team.name: r for r in rosters}
    assert len(rosters) == 17
    tappara = by_name["Tappara"]
    assert tappara.team.league == "liiga"
    assert len(tappara.players) > 20
    assert tappara.extra["leaders"]["22558763"]["W"] == 3
