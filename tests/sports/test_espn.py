"""ESPN client against a recorded response. Never touches the network."""

import inspect
import json
from dataclasses import fields
from datetime import date, datetime

import pytest

from retro_roster_patcher.games.we2002.stat_mapper import StatMapper
from retro_roster_patcher.sports import espn
from retro_roster_patcher.sports.espn import EspnClient
from retro_roster_patcher.sports.models import Player, PlayerStats, Team
from tests.sports.conftest import FIXTURES
from tests.sports.test_fotmob import _transport as _routes

NHL_TEAMS_URL = "https://site.api.espn.com/apis/site/v2/sports/hockey/nhl/teams"
SOCCER_ROSTER_URL = "https://site.api.espn.com/apis/site/v2/sports/soccer/{code}/teams/83/roster"
HOCKEY_ROSTER_URL = "https://site.api.espn.com/apis/site/v2/sports/hockey/nhl/teams/5/roster"


def _soccer_roster(*names):
    """Build a soccer roster body whose players are identifiable by name."""
    return json.dumps(
        {
            "athletes": [
                {
                    "id": 100 + i,
                    "displayName": name,
                    "position": {"name": "Midfielder"},
                    "jersey": str(i + 1),
                }
                for i, name in enumerate(names)
            ]
        }
    ).encode()


def _nhl_teams_body(*teams):
    """Build a teams body in ESPN's sports/leagues/teams envelope."""
    return json.dumps(
        {
            "sports": [
                {
                    "leagues": [
                        {
                            "teams": [
                                {"team": {"id": i + 1, "displayName": name, "abbreviation": code}}
                                for i, (code, name) in enumerate(teams)
                            ]
                        }
                    ]
                }
            ]
        }
    ).encode()


def _roster_transport(bodies):
    """Serve a soccer roster chosen by the league code in the requested URL."""

    def transport(url, headers, timeout):
        transport.calls.append(url)
        return bodies[url.split("/soccer/")[1].split("/")[0]]

    transport.calls = []
    return transport


def _hockey_roster(*names):
    """Build an NHL roster body in ESPN's position-grouped envelope."""
    return json.dumps(
        {
            "athletes": [
                {
                    "position": "Centers",
                    "items": [
                        {
                            "id": 200 + i,
                            "displayName": name,
                            "position": {"abbreviation": "C"},
                            "jersey": str(i + 1),
                        }
                        for i, name in enumerate(names)
                    ],
                }
            ]
        }
    ).encode()


def _grouped_roster(*names):
    """A roster body in the position-grouped envelope ESPN uses for MLB."""
    return json.dumps(
        {
            "athletes": [
                {
                    "position": "Pitchers",
                    "items": [
                        {"id": 400 + i, "displayName": name, "jersey": str(i + 1)}
                        for i, name in enumerate(names)
                    ],
                }
            ]
        }
    ).encode()


def _flat_roster(*names):
    """A roster body in the flat envelope ESPN uses for the NBA."""
    return json.dumps(
        {
            "athletes": [
                {"id": 500 + i, "displayName": name, "jersey": str(i + 1)}
                for i, name in enumerate(names)
            ]
        }
    ).encode()


def _sequence_transport(*bodies):
    """Serve each body in turn, repeating the last, and log the URLs asked for.

    `conftest.replay` serves one recorded body forever, which cannot tell a cache
    hit from a second identical response.
    """

    def transport(url, headers, timeout):
        transport.calls.append(url)
        return bodies[min(len(transport.calls) - 1, len(bodies) - 1)]

    transport.calls = []
    return transport


def test_get_nhl_teams_parses_the_recorded_response(tmp_path, replay):
    client = EspnClient(str(tmp_path), transport=replay("espn_nhl_teams.json"))
    teams = client.get_nhl_teams()

    assert len(teams) == 32

    bruins = teams[1]
    assert bruins.id == 1
    assert bruins.name == "Boston Bruins"
    assert bruins.code == "BOS"


def test_get_nhl_teams_truncates_the_two_fields_it_slices(tmp_path, replay):
    # `code` and `short_name` are the only fields `_parse_teams` transforms rather
    # than copies, and the fixture carries exactly one team past each limit: "UTAH"
    # is its only abbreviation longer than 3 characters, and "Golden Knights" its
    # only shortDisplayName longer than 12.
    client = EspnClient(str(tmp_path), transport=replay("espn_nhl_teams.json"))
    teams = client.get_nhl_teams()

    assert teams[27].code == "UTA"
    assert teams[29].short_name == "Golden Knigh"


def test_results_are_cached_so_the_second_call_skips_the_transport(tmp_path, replay):
    # Asserts the URL too: the replay transport ignores it, so without this nothing
    # would notice the base URL, sport segment or path changing.
    transport = replay("espn_nhl_teams.json")
    client = EspnClient(str(tmp_path), transport=transport)
    client.get_nhl_teams()
    client.get_nhl_teams()

    assert transport.calls == [NHL_TEAMS_URL]


def test_a_squad_cached_for_one_league_is_not_served_for_another(tmp_path):
    # ESPN team ids are league-scoped, so the same id names a different club in
    # each competition. The league code has to reach the cache key or the second
    # league is handed the first league's roster and never issues its request.
    transport = _roster_transport(
        {
            "eng.1": _soccer_roster("Alpha One", "Alpha Two", "Alpha Three"),
            "esp.1": _soccer_roster("Beta One", "Beta Two", "Beta Three"),
        }
    )
    client = EspnClient(str(tmp_path), transport=transport)
    english = client.get_squad(83, league_code="eng.1")
    spanish = client.get_squad(83, league_code="esp.1")

    assert [p.name for p in english] == ["Alpha One", "Alpha Two", "Alpha Three"]
    assert [p.name for p in spanish] == ["Beta One", "Beta Two", "Beta Three"]
    assert transport.calls == [
        SOCCER_ROSTER_URL.format(code="eng.1"),
        SOCCER_ROSTER_URL.format(code="esp.1"),
    ]


def test_a_repeated_squad_request_is_served_from_the_cache(tmp_path):
    # The other half of the claim above: keying by league must not cost the cache.
    transport = _roster_transport({"eng.1": _soccer_roster("Alpha One", "Alpha Two")})
    client = EspnClient(str(tmp_path), transport=transport)
    first = client.get_squad(83, league_code="eng.1")
    second = client.get_squad(83, league_code="eng.1")

    assert [p.name for p in first] == ["Alpha One", "Alpha Two"]
    assert [p.name for p in second] == ["Alpha One", "Alpha Two"]
    assert transport.calls == [SOCCER_ROSTER_URL.format(code="eng.1")]


# The ESPN roster endpoints take no season and answer with the squad as it stands
# today, so the season reaches the cache key and nothing else. Without it the key
# has no time coordinate at all: the first fetch a user ever ran was replayed for
# every later season, with no network call, and reported as a success for the
# season that was asked for.


def test_two_seasons_get_two_hockey_squads_and_a_repeat_gets_the_cache(tmp_path):
    transport = _sequence_transport(
        _hockey_roster("Mats Sundin"),
        _hockey_roster("Auston Matthews"),
    )
    client = EspnClient(str(tmp_path), transport=transport)

    first = client.get_hockey_squad(5, 2024)
    second = client.get_hockey_squad(5, 2026)
    repeat = client.get_hockey_squad(5, 2024)

    assert [p.name for p in first] == ["Mats Sundin"]
    assert [p.name for p in second] == ["Auston Matthews"]
    # Not "Auston Matthews": 2024 keeps its own answer rather than being
    # overwritten by the later season's.
    assert [p.name for p in repeat] == ["Mats Sundin"]
    # Two requests for three calls, and both to the same URL — the season is not
    # on the wire, only in the key. One request would be the collapsed key; three
    # would be no cache at all.
    assert transport.calls == [HOCKEY_ROSTER_URL, HOCKEY_ROSTER_URL]


def test_a_hockey_squad_carries_height_and_head_shot(tmp_path):
    body = json.loads(_hockey_roster("Auston Matthews"))
    body["athletes"][0]["items"][0].update(
        {"height": 75.0, "headshot": {"href": "https://a.espncdn.com/x.png", "alt": ""}}
    )
    client = EspnClient(str(tmp_path), transport=_sequence_transport(json.dumps(body).encode()))
    (player,) = client.get_hockey_squad(5, 2026)
    assert (player.height, player.photo_url) == (75.0, "https://a.espncdn.com/x.png")


def test_a_soccer_squad_carries_height_and_weight(tmp_path):
    body = json.loads(_soccer_roster("Alpha One"))
    body["athletes"][0].update({"height": 75.0, "weight": 170.0})
    transport = _roster_transport({"eng.1": json.dumps(body).encode()})
    (player,) = EspnClient(str(tmp_path), transport=transport).get_squad(83, league_code="eng.1")
    assert (player.height, player.weight) == (75.0, 170.0)


def test_a_soccer_squad_without_them_reports_zero(tmp_path):
    transport = _roster_transport({"eng.1": _soccer_roster("Alpha One")})
    (player,) = EspnClient(str(tmp_path), transport=transport).get_squad(83, league_code="eng.1")
    assert (player.height, player.weight) == (0.0, 0.0)


def test_a_basketball_squad_carries_height_and_experience(tmp_path):
    body = json.loads(_flat_roster("Victor Wembanyama", "Rookie"))
    body["athletes"][0].update({"height": 88.0, "experience": {"years": 2}})
    client = EspnClient(str(tmp_path), transport=_sequence_transport(json.dumps(body).encode()))
    vet, rookie = client.get_basketball_squad(24, 2026)
    assert (vet.height, vet.experience) == (88.0, 2)
    assert (rookie.height, rookie.experience) == (0.0, 0)


def test_a_baseball_squad_carries_height_weight_head_shot_and_service(tmp_path):
    body = json.loads(_grouped_roster("Cal Raleigh"))
    body["athletes"][0]["items"][0].update(
        {
            "height": 74.0,
            "weight": 235.0,
            "headshot": {"href": "https://a.espncdn.com/c.png"},
            "dateOfBirth": "1996-11-26T07:00Z",
            "experience": {"years": 5},
        }
    )
    client = EspnClient(str(tmp_path), transport=_sequence_transport(json.dumps(body).encode()))
    (player,) = client.get_baseball_squad(12, 2026)
    assert (player.height, player.weight, player.photo_url, player.birth_date) == (
        74.0,
        235.0,
        "https://a.espncdn.com/c.png",
        "1996-11-26",
    )
    assert player.experience == 5


def test_a_baseball_squad_without_them_reports_zero_and_no_photo(tmp_path):
    client = EspnClient(str(tmp_path), transport=_sequence_transport(_grouped_roster("Nobody")))
    (player,) = client.get_baseball_squad(12, 2026)
    assert (player.height, player.weight, player.photo_url, player.experience) == (0.0, 0.0, "", 0)


def test_the_hockey_squad_key_names_the_season_on_disk(tmp_path):
    """The file name is the whole mechanism, so it is asserted directly."""
    transport = _sequence_transport(_hockey_roster("Mats Sundin"))
    client = EspnClient(str(tmp_path), transport=transport)
    client.get_hockey_squad(5, 2024)

    assert sorted(f.name for f in tmp_path.iterdir()) == ["espn_hockey_squad_5_2024.json"]


def test_a_hockey_squad_asked_for_without_a_season_gets_its_own_key(tmp_path):
    """`season=None` is a bucket, not a wildcard.

    `get_hockey_squad` is on the public client surface with the season optional,
    so an omitted season must not be served a named season's answer, nor serve
    its own to one.
    """
    transport = _sequence_transport(
        _hockey_roster("No Season"),
        _hockey_roster("Season 2024"),
    )
    client = EspnClient(str(tmp_path), transport=transport)

    anonymous = client.get_hockey_squad(5)
    named = client.get_hockey_squad(5, 2024)

    assert [p.name for p in anonymous] == ["No Season"]
    assert [p.name for p in named] == ["Season 2024"]
    assert sorted(f.name for f in tmp_path.iterdir()) == [
        "espn_hockey_squad_5_2024.json",
        "espn_hockey_squad_5_any.json",
    ]


@pytest.mark.parametrize(
    ("method", "body", "stem"),
    [
        ("get_baseball_squad", _grouped_roster, "espn_baseball_squad"),
        ("get_basketball_squad", _flat_roster, "espn_basketball_squad"),
    ],
)
def test_the_other_two_sports_squad_keys_carry_the_season_too(tmp_path, method, body, stem):
    """The same fix on the two sports no registered game reaches yet.

    The bodies differ because the parsers do — baseball groups its athletes by
    role and basketball returns a flat list — so one shared fixture would silently
    parse to nothing for one of them.
    """
    transport = _sequence_transport(body("Alpha"), body("Beta"))
    client = EspnClient(str(tmp_path), transport=transport)

    first = getattr(client, method)(7, 2024)
    second = getattr(client, method)(7, 2023)
    repeat = getattr(client, method)(7, 2024)

    assert [p.name for p in first] == ["Alpha"]
    assert [p.name for p in second] == ["Beta"]
    assert [p.name for p in repeat] == ["Alpha"]
    assert sorted(f.name for f in tmp_path.iterdir()) == [
        f"{stem}_7_2023.json",
        f"{stem}_7_2024.json",
    ]


def test_two_seasons_get_two_soccer_squads_without_losing_the_league_code(tmp_path):
    """The season joins the league code in the key; it does not replace it.

    Two seasons and two league codes in one run, because the code was already
    load-bearing — ESPN team ids are league-scoped — and a key rebuilt around the
    season could have dropped it.
    """
    transport = _sequence_transport(
        _soccer_roster("Alpha 2024"),
        _soccer_roster("Alpha 2023"),
        _soccer_roster("Beta 2024"),
    )
    client = EspnClient(str(tmp_path), transport=transport)

    eng_2024 = client.get_squad(83, league_code="eng.1", season=2024)
    eng_2023 = client.get_squad(83, league_code="eng.1", season=2023)
    esp_2024 = client.get_squad(83, league_code="esp.1", season=2024)

    assert [p.name for p in eng_2024] == ["Alpha 2024"]
    assert [p.name for p in eng_2023] == ["Alpha 2023"]
    assert [p.name for p in esp_2024] == ["Beta 2024"]
    assert sorted(f.name for f in tmp_path.iterdir()) == [
        "espn_squad_eng.1_83_2023.json",
        "espn_squad_eng.1_83_2024.json",
        "espn_squad_esp.1_83_2024.json",
    ]


def test_the_season_get_teams_was_given_and_dropped_now_reaches_its_key(tmp_path):
    """`get_teams` always took a `season` and used it for nothing at all.

    Neither the request nor the key carried it, so a caller that asked for two
    seasons got one answer and no sign that its argument had been ignored.
    """
    transport = _sequence_transport(
        _nhl_teams_body(("BOS", "Boston Bruins")),
        _nhl_teams_body(("QUE", "Quebec Nordiques")),
    )
    client = EspnClient(str(tmp_path), transport=transport)

    modern = client.get_teams(2001, 2024)
    historical = client.get_teams(2001, 1994)

    assert [t.name for t in modern] == ["Boston Bruins"]
    assert [t.name for t in historical] == ["Quebec Nordiques"]
    assert sorted(f.name for f in tmp_path.iterdir()) == [
        "espn_teams_2001_1994.json",
        "espn_teams_2001_2024.json",
    ]


def test_a_transport_failure_yields_no_teams_rather_than_crashing(tmp_path):
    def failing(url, headers, timeout):
        raise OSError("no network")

    client = EspnClient(str(tmp_path), transport=failing)
    assert client.get_nhl_teams() == []


@pytest.mark.parametrize(
    "payload",
    [
        b'{"sports": []}',
        b'{"sports": [{"leagues": []}]}',
    ],
)
def test_a_truncated_teams_payload_yields_no_teams_rather_than_an_index_error(tmp_path, payload):
    # `sports[0]` and `leagues[0]` were indexed unguarded, so an empty list at
    # either level raised IndexError out of a method whose contract is to return
    # a list.
    def transport(url, headers, timeout):
        return payload

    client = EspnClient(str(tmp_path), transport=transport)
    assert client.get_nhl_teams() == []


def test_a_payload_that_parses_to_no_teams_is_not_cached(tmp_path):
    # A body carrying zero teams is still a truthy dict, so caching on the body
    # rather than on the parse saved it and served [] for every later call — the
    # failure outlived the run that caused it. Cache what parsed, not what arrived.
    bodies = [
        b'{"sports": [{"leagues": [{"teams": []}]}]}',
        _nhl_teams_body(("BOS", "Boston Bruins"), ("TOR", "Toronto Maple Leafs")),
    ]

    def transport(url, headers, timeout):
        transport.calls.append(url)
        return bodies[min(len(transport.calls) - 1, len(bodies) - 1)]

    transport.calls = []
    client = EspnClient(str(tmp_path), transport=transport)

    assert client.get_nhl_teams() == []
    assert [t.code for t in client.get_nhl_teams()] == ["BOS", "TOR"]
    assert transport.calls == [NHL_TEAMS_URL, NHL_TEAMS_URL]


def test_the_status_callback_reports_the_fetch(tmp_path, replay):
    seen = []
    client = EspnClient(
        str(tmp_path), on_status=seen.append, transport=replay("espn_nhl_teams.json")
    )
    client.get_nhl_teams()

    # No space after "Fetching": the path supplies the separator.
    assert seen == ["Fetching/nhl/teams..."]


def test_a_raising_status_callback_is_not_mistaken_for_a_failed_fetch(tmp_path, replay):
    # Only the request belongs inside the `try`. With the callback in there too, a
    # raising `on_status` was caught as if the fetch had failed and the caller got an
    # empty result. The test above pins the other half: a failing request is still
    # swallowed.
    def raising(message):
        raise RuntimeError("the progress UI went away")

    client = EspnClient(str(tmp_path), on_status=raising, transport=replay("espn_nhl_teams.json"))

    with pytest.raises(RuntimeError):
        client.get_nhl_teams()


# Every public method that issues a request, with arguments that reach the wire.
# `get_squad` needs its league code passed: without one the client looks the league
# up in the on-disk cache, finds nothing, and returns before making a request.
NETWORK_CALLS = {
    "get_teams": ((2001,), {}),
    "get_squad": ((359,), {"league_code": "eng.1"}),
    # Reaches the wire for the leaders document; the empty body it gets back
    # names no athletes, so no per-athlete request follows.
    "get_player_stats": ((359, 2025), {"league_code": "eng.1"}),
    "get_nhl_teams": ((), {}),
    "get_hockey_squad": ((1,), {}),
    "get_hockey_team_leaders": ((1,), {}),
    "get_mlb_teams": ((), {}),
    "get_baseball_squad": ((1,), {}),
    "get_baseball_team_leaders": ((1,), {}),
    "get_baseball_athlete_stats": ((1, 2025), {}),
    "get_baseball_splits": ((1, 2025), {}),
    "get_baseball_career": ((1, 2025), {}),
    # The game list is the first request; an empty one ends the lookup.
    "get_baseball_lineup": ((1, 2025), {}),
    "get_basketball_starters": ((1, 2025), {}),
    "get_hockey_dressed": ((1, 2025), {}),
    "get_nba_teams": ((), {}),
    "get_basketball_squad": ((1,), {}),
    "get_basketball_team_leaders": ((1,), {}),
    # The team's schedule is the first request; an empty one ends the lookup.
    "get_lineup": ((359, 2001), {}),
    "get_league_logo": ((2001,), {}),
    "get_team": ((132,), {}),
    "get_group_teams": ((2009, 2026), {}),
    "matches_played": ((5, 2009), {}),
}

# Public members that answer from module constants and never make a request.
OFFLINE_MEMBERS = {"get_featured_leagues", "get_leagues"}


def test_the_leak_guard_covers_every_public_member(assert_public_members_are_classified):
    assert_public_members_are_classified(EspnClient, NETWORK_CALLS, OFFLINE_MEMBERS)


def test_no_call_site_falls_back_to_the_default_transport(tmp_path, assert_no_transport_leak):
    assert_no_transport_leak(EspnClient, NETWORK_CALLS, str(tmp_path))


# Every leaders test above this line drove `get_hockey_team_leaders` with `{}`, so
# `data.get("categories", [])` was empty and the parse loop — including
# `_extract_pid` — never ran once. NHL94's `fetch` calls this method per team.

LEADERS_URL = (
    "https://sports.core.api.espn.com/v2/sports/hockey/leagues/nhl"
    "/seasons/2026/types/2/teams/5/leaders"
)


def _leaders_body(categories):
    """Build a leaders body from `[(abbreviation, [(athlete, value), ...]), ...]`."""
    return json.dumps(
        {
            "categories": [
                {
                    "abbreviation": abbrev,
                    "leaders": [{"athlete": athlete, "value": value} for athlete, value in entries],
                }
                for abbrev, entries in categories
            ]
        }
    ).encode()


def _body_transport(body):
    def transport(url, headers, timeout):
        transport.calls.append(url)
        return body

    transport.calls = []
    return transport


def _leaders(tmp_path, categories):
    transport = _body_transport(_leaders_body(categories))
    client = EspnClient(str(tmp_path), transport=transport)
    return client.get_hockey_team_leaders(5), transport


def test_an_athlete_id_becomes_a_string_key(tmp_path):
    # ESPN sends the id as a JSON number here and as a string elsewhere; the stat
    # dict is keyed by str either way, and NHL94's mapper looks players up by the
    # string form.
    stats, _ = _leaders(tmp_path, [("G", [({"id": 4024123}, 26)])])
    assert stats == {"4024123": {"G": 26}}


def test_two_categories_merge_into_one_stat_dict_per_player(tmp_path):
    # The branch that reuses an existing `stats[pid]` instead of replacing it.
    # With one category it cannot be told from a plain assignment.
    stats, _ = _leaders(
        tmp_path,
        [("G", [({"id": 1}, 26)]), ("A", [({"id": 1}, 22)])],
    )
    assert stats == {"1": {"G": 26, "A": 22}}


def test_two_players_in_one_category_stay_separate(tmp_path):
    stats, _ = _leaders(tmp_path, [("G", [({"id": 1}, 26), ({"id": 2}, 9)])])
    assert stats == {"1": {"G": 26}, "2": {"G": 9}}


def test_an_athlete_given_only_as_a_reference_link_is_resolved(tmp_path):
    # The core API returns unexpanded `$ref` links for most athletes, so this is
    # the common shape and not the exotic one.
    ref = {"$ref": "http://sports.core.api.espn.com/v2/.../athletes/4024123?lang=en&region=us"}
    stats, _ = _leaders(tmp_path, [("G", [(ref, 26)])])
    assert stats == {"4024123": {"G": 26}}


def test_a_reference_link_with_no_query_string_still_resolves(tmp_path):
    ref = {"$ref": "http://sports.core.api.espn.com/v2/.../athletes/4024123"}
    stats, _ = _leaders(tmp_path, [("G", [(ref, 26)])])
    assert stats == {"4024123": {"G": 26}}


def test_an_explicit_id_wins_over_a_reference_link(tmp_path):
    ref = {"id": 7, "$ref": "http://example.invalid/athletes/4024123"}
    stats, _ = _leaders(tmp_path, [("G", [(ref, 26)])])
    assert stats == {"7": {"G": 26}}


def test_a_link_that_points_at_something_other_than_an_athlete_is_skipped(tmp_path):
    ref = {"$ref": "http://sports.core.api.espn.com/v2/.../teams/5?lang=en"}
    stats, _ = _leaders(tmp_path, [("G", [(ref, 26)])])
    assert stats == {}


def test_an_athlete_that_is_not_an_object_is_skipped(tmp_path):
    stats, _ = _leaders(tmp_path, [("G", [("4024123", 26)])])
    assert stats == {}


def test_an_athlete_with_neither_an_id_nor_a_link_is_skipped(tmp_path):
    stats, _ = _leaders(tmp_path, [("G", [({"displayName": "Someone"}, 26)])])
    assert stats == {}


def test_one_unusable_entry_does_not_cost_the_usable_one_beside_it(tmp_path):
    # `continue`, not `break`: a leaders list is one JSON array and a single
    # unresolvable athlete in it must not truncate the team's stats.
    stats, _ = _leaders(tmp_path, [("G", [({}, 26), ({"id": 2}, 9)])])
    assert stats == {"2": {"G": 9}}


def test_a_category_with_no_abbreviation_is_keyed_by_the_empty_string(tmp_path):
    body = json.dumps({"categories": [{"leaders": [{"athlete": {"id": 1}, "value": 3}]}]}).encode()
    client = EspnClient(str(tmp_path), transport=_body_transport(body))
    assert client.get_hockey_team_leaders(5) == {"1": {"": 3}}


def test_an_entry_with_no_value_is_recorded_as_zero(tmp_path):
    body = json.dumps({"categories": [{"abbreviation": "G", "leaders": [{"athlete": {"id": 1}}]}]})
    client = EspnClient(str(tmp_path), transport=_body_transport(body.encode()))
    assert client.get_hockey_team_leaders(5) == {"1": {"G": 0}}


def _leaders_calls(transport):
    # The leaders methods also fetch the squad, for each player's own line.
    return [url for url in transport.calls if url.endswith("/leaders")]


def test_the_leaders_request_names_the_season_and_the_team(tmp_path):
    _, transport = _leaders(tmp_path, [("G", [({"id": 1}, 26)])])
    assert _leaders_calls(transport) == [LEADERS_URL]


def test_a_second_call_is_served_from_the_parsed_stats_on_disk(tmp_path):
    # What is cached is the parsed `stats`, not the body — so a cache hit skips
    # `_extract_pid` entirely and must still answer with the same dict.
    transport = _body_transport(_leaders_body([("G", [({"id": 1}, 26)])]))
    client = EspnClient(str(tmp_path), transport=transport)
    client.get_hockey_team_leaders(5)
    second = client.get_hockey_team_leaders(5)
    assert second == {"1": {"G": 26}}
    assert _leaders_calls(transport) == [LEADERS_URL]


def test_a_payload_that_parses_to_no_stats_is_asked_for_again(tmp_path):
    transport = _body_transport(_leaders_body([("G", [({}, 26)])]))
    client = EspnClient(str(tmp_path), transport=transport)
    client.get_hockey_team_leaders(5)
    client.get_hockey_team_leaders(5)
    assert _leaders_calls(transport) == [LEADERS_URL, LEADERS_URL]


def test_a_payload_that_parses_to_no_stats_leaves_no_file_behind(tmp_path):
    # `if stats:`. Dropping that guard is invisible from the return value — an empty
    # dict is falsy, so `_load_cache`'s `if cached:` rejects it and the next call goes
    # to the wire either way. The file itself is the only trace.
    body = _leaders_body([("G", [({}, 26)])])
    client = EspnClient(str(tmp_path), transport=_body_transport(body))
    client.get_hockey_team_leaders(5)
    assert [p.name for p in tmp_path.iterdir() if "leaders" in p.name] == []


def test_an_athlete_sent_as_a_list_is_skipped_rather_than_crashing(tmp_path):
    # The `isinstance(athlete, dict)` guard, pinned against something that is not
    # a string: a guard written as "not a str" would let this through and then
    # raise `AttributeError` on `.get` in the middle of a team's stats.
    stats, _ = _leaders(tmp_path, [("G", [([], 26)])])
    assert stats == {}


def test_an_athlete_sent_as_null_is_skipped_rather_than_crashing(tmp_path):
    body = json.dumps(
        {"categories": [{"abbreviation": "G", "leaders": [{"athlete": None, "value": 26}]}]}
    ).encode()
    client = EspnClient(str(tmp_path), transport=_body_transport(body))
    assert client.get_hockey_team_leaders(5) == {}


# `get_player_stats` returned `[]` under the docstring "ESPN doesn't provide
# historical stats". It does: the same core API the three leaders methods above
# already use serves soccer, keyless, and `tests/fixtures/api/record.py` carries the
# two URLs these fixtures were recorded from. There is no bulk endpoint —
# `/athletes` on a team is a 404 — so it is the team's leaders document to enumerate
# the athletes, then one statistics document each.

SOCCER_LEADERS_URL = (
    "https://sports.core.api.espn.com/v2/sports/soccer/leagues/eng.1"
    "/seasons/2025/types/1/teams/364/leaders"
)

# The 25 athletes the recorded leaders document names, in first-seen order across its
# twelve categories. `get_player_stats` requests one document per athlete in this
# order, and the URL list is the only thing that can show it asked for the right ones.
RECORDED_ATHLETES = [
    304901,
    249524,
    173896,
    157892,
    257206,
    274632,
    303748,
    235662,
    249299,
    323110,
    234306,
    379588,
    251634,
    190257,
    104943,
    196876,
    281119,
    102053,
    250183,
    274742,
    152479,
    356075,
    194121,
    280806,
    414255,
]

# Which of ESPN's four statistics categories each field the parser reads lives
# in. The recorded document is the authority; this is what lets a synthetic body
# put a value where the parser will look for it.
_CATEGORY_OF = {
    "appearances": "general",
    "minutes": "general",
    "starts": "general",
    "passPct": "general",
    "foulsCommitted": "general",
    "foulsSuffered": "general",
    "yellowCards": "general",
    "redCards": "general",
    "avgRatingFromCorrespondent": "general",
    "avgRatingFromEditor": "general",
    "totalGoals": "offensive",
    "goalAssists": "offensive",
    "totalShots": "offensive",
    "shotsOnTarget": "offensive",
    "totalPasses": "offensive",
    "totalTackles": "defensive",
    "interceptions": "defensive",
    "blockedShots": "defensive",
    "effectiveTackles": "defensive",
    "totalClearance": "defensive",
    "saves": "goalKeeping",
    "goalsConceded": "goalKeeping",
    "cleanSheet": "goalKeeping",
    "headedGoals": "offensive",
    "totalCrosses": "offensive",
    "accurateCrosses": "offensive",
    "totalLongBalls": "offensive",
    "accurateLongBalls": "offensive",
    "freeKickGoals": "offensive",
    "leftFootedShots": "offensive",
    "rightFootedShots": "offensive",
}


def _soccer_stats_url(athlete_id, season=2025, team_id=364, code="eng.1"):
    return (
        f"https://sports.core.api.espn.com/v2/sports/soccer/leagues/{code}"
        f"/seasons/{season}/types/1/teams/{team_id}/athletes/{athlete_id}/statistics"
    )


def _soccer_leaders_body(*athlete_ids, categories=1):
    """A leaders body naming these athletes, by `$ref`, in every category."""
    return json.dumps(
        {
            "categories": [
                {
                    "abbreviation": f"C{c}",
                    "leaders": [
                        {
                            "athlete": {
                                "$ref": "http://sports.core.api.espn.com/v2/sports/soccer"
                                f"/leagues/eng.1/seasons/2025/athletes/{aid}?lang=en&region=us"
                            },
                            "value": 1.0,
                        }
                        for aid in athlete_ids
                    ],
                }
                for c in range(categories)
            ]
        }
    ).encode()


def _athlete_stats_body(**stats):
    """A statistics document in ESPN's `splits.categories[].stats[]` shape."""
    groups = {}
    for name, value in stats.items():
        groups.setdefault(_CATEGORY_OF[name], []).append({"name": name, "value": value})
    return json.dumps(
        {
            "splits": {
                "categories": [{"name": name, "stats": entries} for name, entries in groups.items()]
            }
        }
    ).encode()


def _soccer_transport(leaders_body, by_athlete, fallback=b"{}"):
    """Serve the leaders body for the leaders URL and a document per athlete."""

    def transport(url, headers, timeout):
        transport.calls.append(url)
        if url.endswith("/leaders"):
            return leaders_body
        athlete_id = int(url.split("/athletes/")[1].split("/")[0])
        return by_athlete.get(athlete_id, fallback)

    transport.calls = []
    return transport


def _recorded_transport():
    """Replay the two recorded documents: the real leaders list, one real athlete."""
    leaders = (FIXTURES / "espn_soccer_leaders.json").read_bytes()
    athlete = (FIXTURES / "espn_soccer_athlete_stats.json").read_bytes()

    def transport(url, headers, timeout):
        transport.calls.append(url)
        return leaders if url.endswith("/leaders") else athlete

    transport.calls = []
    return transport


def test_the_recorded_statistics_document_becomes_one_player_stats(tmp_path):
    # Field for field against the document `record.py` fetched, so a provider
    # renaming `totalGoals` or moving it between categories fails here rather than
    # showing up as a league of strikers who never scored.
    client = EspnClient(str(tmp_path), transport=_recorded_transport())
    stats = client.get_player_stats(364, 2025, league_code="eng.1")

    assert stats[0].player_id == 304901
    assert stats[0].appearances == 28
    assert stats[0].minutes == 1810
    assert stats[0].lineups == 21
    assert stats[0].goals == 11
    assert stats[0].assists == 4
    assert stats[0].shots_total == 65
    assert stats[0].shots_on == 19
    assert stats[0].passes_total == 400
    assert stats[0].tackles_total == 11
    assert stats[0].interceptions == 3
    assert stats[0].blocks == 17
    assert stats[0].fouls_committed == 35
    assert stats[0].fouls_drawn == 12
    assert stats[0].cards_yellow == 0
    assert stats[0].cards_red == 0


def test_the_pass_percentage_arrives_as_a_fraction_and_is_stored_as_a_percentage(tmp_path):
    # `general.passPct` reads `0.768` in the recorded document where `displayValue`
    # says `"0.8"`; `PlayerStats.passes_accuracy` is declared a percentage, so the
    # fraction is scaled rather than stored as it arrives. No rating assertion can
    # catch this: `pass_accuracy` is percentiled league-wide, so scaling every player
    # by the same hundred leaves every rating in the game exactly as it was.
    client = EspnClient(str(tmp_path), transport=_recorded_transport())
    assert client.get_player_stats(364, 2025, league_code="eng.1")[0].passes_accuracy == 76.8


def test_the_recorded_document_leaves_the_rating_unset(tmp_path):
    # All four `avgRatingFrom*` fields read 0.0 for soccer. `None` is what
    # `PlayerStats.rating` has always used for an absent rating, so this
    # answers with that rather than claiming every player was rated zero.
    client = EspnClient(str(tmp_path), transport=_recorded_transport())
    assert client.get_player_stats(364, 2025, league_code="eng.1")[0].rating is None


def test_the_recorded_leaders_document_names_twenty_five_athletes_once_each(tmp_path):
    # Twelve categories of twenty-five entries name the same players over and
    # over. Without the deduplication this is 300 statistics requests a team.
    client = EspnClient(str(tmp_path), transport=_recorded_transport())
    assert client._soccer_stat_athletes(364, "eng.1", 2025) == RECORDED_ATHLETES


def test_the_requests_are_the_leaders_document_and_then_one_per_athlete(tmp_path):
    transport = _recorded_transport()
    client = EspnClient(str(tmp_path), transport=transport)
    client.get_player_stats(364, 2025, league_code="eng.1")

    # The leaders document gates the rest; the athlete requests then overlap, so
    # their arrival order is not defined -- each athlete exactly once is.
    assert transport.calls[0] == SOCCER_LEADERS_URL
    assert sorted(transport.calls[1:]) == sorted(
        _soccer_stats_url(aid) for aid in RECORDED_ATHLETES
    )


def test_every_record_declares_the_four_stats_espn_never_reports(tmp_path):
    client = EspnClient(str(tmp_path), transport=_recorded_transport())
    stats = client.get_player_stats(364, 2025, league_code="eng.1")
    assert stats[0].unsupplied == (
        "duels_total",
        "duels_won",
        "dribbles_attempts",
        "dribbles_success",
    )
    assert {s.unsupplied for s in stats} == {stats[0].unsupplied}


def test_the_four_names_are_fields_that_exist_on_player_stats():
    # A misspelt name here matches no field, so the mapper goes on rating the
    # filler zero and the collapse it exists to prevent comes back silently.
    declared = {f.name for f in fields(PlayerStats)}
    assert (set(espn.SOCCER_UNSUPPLIED_STATS) - declared) == set()


def test_the_declared_absences_are_exactly_the_fields_left_at_zero(tmp_path):
    # The filler values and the declaration have to agree: a field named absent
    # but actually filled would throw a measurement away, and a field left at
    # zero and not named is the original bug.
    client = EspnClient(str(tmp_path), transport=_recorded_transport())
    stats = client.get_player_stats(364, 2025, league_code="eng.1")[0]
    assert stats.duels_total == 0
    assert stats.duels_won == 0
    assert stats.dribbles_attempts == 0
    assert stats.dribbles_success == 0


def test_the_mapper_this_constant_describes_does_not_read_it():
    # `StatMapper` had a `CATEGORY_INPUTS` table naming the `PlayerStats` fields each
    # rating category reads, and gated on its intersection with this constant. It was
    # removed to restore the original patcher's bytes; this pins the removal.
    #
    # The consequence is in `tests/games/we2002/test_stat_mapper.py`: `body_balance`,
    # `technique` and `dribble` percentile a filler zero to the floor for every player
    # in the league. That is upstream's behaviour, it is wrong, and it is preserved.
    assert hasattr(StatMapper, "CATEGORY_INPUTS") is False


def test_three_athletes_with_three_documents_get_three_different_records(tmp_path):
    # The recorded fixture is a single athlete replayed for all 25, which cannot tell
    # a working parser from one that returns a constant. These three differ in every
    # field asserted.
    transport = _soccer_transport(
        _soccer_leaders_body(1, 2, 3),
        {
            1: _athlete_stats_body(
                appearances=30.0, minutes=2700.0, starts=30.0, totalGoals=24.0, passPct=0.83
            ),
            2: _athlete_stats_body(
                appearances=20.0, minutes=900.0, starts=8.0, totalGoals=3.0, passPct=0.71
            ),
            3: _athlete_stats_body(
                appearances=5.0, minutes=140.0, starts=1.0, totalGoals=0.0, passPct=0.6
            ),
        },
    )
    client = EspnClient(str(tmp_path), transport=transport)
    stats = client.get_player_stats(364, 2025, league_code="eng.1")

    assert [s.player_id for s in stats] == [1, 2, 3]
    assert [s.appearances for s in stats] == [30, 20, 5]
    assert [s.minutes for s in stats] == [2700, 900, 140]
    assert [s.lineups for s in stats] == [30, 8, 1]
    assert [s.goals for s in stats] == [24, 3, 0]
    assert [s.passes_accuracy for s in stats] == [83.0, 71.0, 60.0]


def test_keeping_heading_crossing_and_footedness_are_read(tmp_path):
    names = {
        "saves": "saves",
        "goalsConceded": "goals_conceded",
        "cleanSheet": "clean_sheets",
        "headedGoals": "headed_goals",
        "totalCrosses": "crosses_total",
        "accurateCrosses": "crosses_accurate",
        "totalLongBalls": "long_balls_total",
        "accurateLongBalls": "long_balls_accurate",
        "freeKickGoals": "free_kick_goals",
        "leftFootedShots": "left_foot_shots",
        "rightFootedShots": "right_foot_shots",
        "effectiveTackles": "tackles_won",
        "totalClearance": "clearances",
    }
    body = _athlete_stats_body(**{espn_name: float(k + 1) for k, espn_name in enumerate(names)})
    transport = _soccer_transport(_soccer_leaders_body(1), {1: body})
    (stats,) = EspnClient(str(tmp_path), transport=transport).get_player_stats(
        364, 2025, league_code="eng.1"
    )
    assert [getattr(stats, field) for field in names.values()] == list(range(1, len(names) + 1))


def test_a_populated_rating_field_is_kept(tmp_path):
    # The zero the recorded document carries is not a rule about the endpoint, so
    # a feed that starts filling one of the four is not discarded.
    transport = _soccer_transport(
        _soccer_leaders_body(1, 2),
        {
            1: _athlete_stats_body(appearances=10.0, avgRatingFromCorrespondent=7.4),
            2: _athlete_stats_body(appearances=10.0, avgRatingFromCorrespondent=0.0),
        },
    )
    client = EspnClient(str(tmp_path), transport=transport)
    stats = client.get_player_stats(364, 2025, league_code="eng.1")
    assert stats[0].rating == 7.4
    assert stats[1].rating is None


def test_a_later_rating_field_is_used_when_the_first_is_empty(tmp_path):
    transport = _soccer_transport(
        _soccer_leaders_body(1),
        {1: _athlete_stats_body(avgRatingFromCorrespondent=0.0, avgRatingFromEditor=6.9)},
    )
    client = EspnClient(str(tmp_path), transport=transport)
    assert client.get_player_stats(364, 2025, league_code="eng.1")[0].rating == 6.9


def test_an_athlete_whose_document_has_no_categories_yields_no_record(tmp_path):
    # A player with twenty zeroes is not the same as a player with no record:
    # `map_player` reads `appearances == 0` and falls back, but every other
    # consumer would see a full season of nothing.
    transport = _soccer_transport(
        _soccer_leaders_body(1, 2),
        {1: _athlete_stats_body(appearances=30.0, totalGoals=9.0)},
        fallback=json.dumps({"splits": {"categories": []}}).encode(),
    )
    client = EspnClient(str(tmp_path), transport=transport)
    stats = client.get_player_stats(364, 2025, league_code="eng.1")
    assert [s.player_id for s in stats] == [1]
    # The athletes' documents are fetched concurrently: their order is not fixed.
    assert transport.calls[0] == SOCCER_LEADERS_URL
    assert sorted(transport.calls[1:]) == sorted([_soccer_stats_url(1), _soccer_stats_url(2)])


def test_a_null_stat_value_costs_that_field_and_not_the_record(tmp_path):
    transport = _soccer_transport(
        _soccer_leaders_body(1),
        {1: _athlete_stats_body(appearances=30.0, minutes=None, totalGoals=9.0)},
    )
    client = EspnClient(str(tmp_path), transport=transport)
    stats = client.get_player_stats(364, 2025, league_code="eng.1")
    assert stats[0].minutes == 0
    assert stats[0].goals == 9


def test_a_leaders_document_that_fails_to_arrive_yields_no_stats(tmp_path):
    def failing(url, headers, timeout):
        raise OSError("connection reset")

    client = EspnClient(str(tmp_path), transport=failing)
    assert client.get_player_stats(364, 2025, league_code="eng.1") == []


def test_stats_for_a_team_in_no_known_league_are_not_requested(tmp_path):
    # No league code, and nothing cached to resolve one from, so there is no URL
    # to build. Asserted through the call log: returning `[]` after asking for a
    # malformed URL would look the same from the outside.
    transport = _soccer_transport(_soccer_leaders_body(1), {})
    client = EspnClient(str(tmp_path), transport=transport)
    assert client.get_player_stats(99999, 2025) == []
    assert transport.calls == []


def test_a_second_fetch_of_the_same_team_and_season_makes_no_request(tmp_path):
    transport = _recorded_transport()
    client = EspnClient(str(tmp_path), transport=transport)
    first = client.get_player_stats(364, 2025, league_code="eng.1")
    calls_after_first = list(transport.calls)
    second = client.get_player_stats(364, 2025, league_code="eng.1")

    assert [s.player_id for s in second] == [s.player_id for s in first]
    assert transport.calls == calls_after_first


def test_two_seasons_get_two_sets_of_documents(tmp_path):
    # The season is in every key in this client, and these two answers differ, so
    # a key that dropped it would serve the 2024 record for the 2025 question and
    # report it as a success for 2025.
    transport = _soccer_transport(
        _soccer_leaders_body(1),
        {1: _athlete_stats_body(appearances=30.0, totalGoals=24.0)},
    )
    client = EspnClient(str(tmp_path), transport=transport)
    client.get_player_stats(364, 2025, league_code="eng.1")
    calls_2025 = list(transport.calls)
    client.get_player_stats(364, 2024, league_code="eng.1")

    assert calls_2025 == [SOCCER_LEADERS_URL, _soccer_stats_url(1, season=2025)]
    assert transport.calls[len(calls_2025) :] == [
        SOCCER_LEADERS_URL.replace("/seasons/2025/", "/seasons/2024/"),
        _soccer_stats_url(1, season=2024),
    ]


def test_the_cached_documents_name_the_league_the_team_and_the_season_on_disk(tmp_path):
    transport = _soccer_transport(
        _soccer_leaders_body(7),
        {7: _athlete_stats_body(appearances=30.0)},
    )
    client = EspnClient(str(tmp_path), transport=transport)
    client.get_player_stats(364, 2025, league_code="eng.1")

    assert (tmp_path / "espn_soccer_leaders_eng.1_364_2025.json").exists() is True
    assert (tmp_path / "espn_soccer_stats_eng.1_364_2025_7.json").exists() is True


def test_one_athlete_already_cached_is_not_requested_again(tmp_path):
    # Per athlete, not per team: a league fetch is ~500 requests and one that dies
    # partway must not throw away the work of the teams that finished.
    transport = _soccer_transport(
        _soccer_leaders_body(1, 2),
        {
            1: _athlete_stats_body(appearances=30.0, totalGoals=24.0),
            2: _athlete_stats_body(appearances=12.0, totalGoals=1.0),
        },
    )
    client = EspnClient(str(tmp_path), transport=transport)
    client._soccer_athlete_stats(364, "eng.1", 2025, 1)
    calls_before = list(transport.calls)
    stats = client.get_player_stats(364, 2025, league_code="eng.1")

    assert calls_before == [_soccer_stats_url(1)]
    assert [s.goals for s in stats] == [24, 1]
    assert transport.calls == calls_before + [SOCCER_LEADERS_URL, _soccer_stats_url(2)]


def test_a_squad_asked_for_without_a_league_code_resolves_it_from_the_cached_teams(tmp_path):
    # `WE2002Patcher.fetch` calls `get_teams` and then `get_squad`, and only the first
    # is told the league. This lookup carries the code across, and it was reading
    # `espn_teams_{id}` — a key nothing has written since the season joined it — so it
    # always answered `None` and `get_squad` returned [] without issuing a request.
    def transport(url, headers, timeout):
        transport.calls.append(url)
        if url.endswith("/teams"):
            return _nhl_teams_body(("LIV", "Liverpool"), ("MUN", "Manchester United"))
        return _soccer_roster("Alpha One", "Alpha Two")

    transport.calls = []
    client = EspnClient(str(tmp_path), transport=transport)
    client.get_teams(2001, 2025)
    squad = client.get_squad(2, season=2025)

    assert [p.name for p in squad] == ["Alpha One", "Alpha Two"]
    assert transport.calls == [
        "https://site.api.espn.com/apis/site/v2/sports/soccer/eng.1/teams",
        "https://site.api.espn.com/apis/site/v2/sports/soccer/eng.1/teams/2/roster",
    ]


def test_the_teams_cached_for_one_season_do_not_resolve_another_seasons_squad(tmp_path):
    # The season is in the teams key for the same reason it is in every other
    # key, and a lookup that ignored it would answer a 2024 question from a 2025
    # cache — and resolve a team that changed competition to the wrong league.
    def transport(url, headers, timeout):
        transport.calls.append(url)
        return _nhl_teams_body(("LIV", "Liverpool"))

    transport.calls = []
    client = EspnClient(str(tmp_path), transport=transport)
    client.get_teams(2001, 2025)
    assert client.get_squad(1, season=2024) == []
    assert transport.calls == ["https://site.api.espn.com/apis/site/v2/sports/soccer/eng.1/teams"]


def test_a_league_carries_the_season_it_was_asked_about(tmp_path):
    # `WE2002Patcher.fetch` puts this object straight onto the `LeagueData` it
    # returns and `serde` writes it to the rosters file, so a `League` that
    # ignored the argument stamped every rosters file with the current calendar
    # year whatever season produced it.
    client = EspnClient(str(tmp_path))
    assert client.get_leagues(id=2001, season=2024)[0].season == 2024
    assert client.get_leagues(season=2024)[0].season == 2024


def test_a_league_asked_for_without_a_season_falls_back_to_the_calendar_year(tmp_path):
    # Which is what `get_featured_leagues` wants: a featured list has no season
    # in the question.
    client = EspnClient(str(tmp_path))
    assert client.get_leagues(id=2001)[0].season == datetime.now().year
    assert client.get_featured_leagues()[0].season == datetime.now().year


@pytest.mark.parametrize(
    ("method", "expected"),
    [
        ("get_squad", ["self", "team_id", "season", "league_code"]),
        ("get_player_stats", ["self", "team_id", "season", "league_code"]),
    ],
)
def test_a_soccer_methods_parameters_are_exactly_these_in_this_order(method, expected):
    # `WE2002Patcher.fetch` calls both of these positionally and passes the season
    # second. When `get_squad`'s second parameter was `league_code`, the season landed
    # in it, `"2024"` matched no league, and every squad came back empty with nothing
    # raised anywhere. This pins the order itself, not the one call site.
    assert list(inspect.signature(getattr(EspnClient, method)).parameters) == expected


def test_athlete_requests_overlap_but_the_result_keeps_leaders_order(tmp_path):
    import threading
    import time

    ids = [11, 12, 13, 14]
    barrier = threading.Barrier(len(ids), timeout=5)  # passes only if all are in flight at once
    body = _athlete_stats_body(minutes=90.0)

    def transport(url, headers, timeout):
        if url.endswith("/leaders"):
            return _soccer_leaders_body(*ids)
        athlete_id = int(url.split("/athletes/")[1].split("/")[0])
        barrier.wait()
        time.sleep(0.05 if athlete_id == ids[0] else 0)  # finish the first one last
        return body

    client = EspnClient(str(tmp_path), transport=transport)
    stats = client.get_player_stats(364, 2025, league_code="eng.1")
    assert [s.player_id for s in stats] == ids


def test_one_failing_athlete_request_costs_only_that_athlete(tmp_path):
    body = _athlete_stats_body(minutes=90.0)

    def transport(url, headers, timeout):
        if url.endswith("/leaders"):
            return _soccer_leaders_body(1, 2, 3)
        if "/athletes/2/" in url:
            raise OSError("reset")
        return body

    client = EspnClient(str(tmp_path), transport=transport)
    stats = client.get_player_stats(364, 2025, league_code="eng.1")
    assert [s.player_id for s in stats] == [1, 3]


def test_the_network_guard_sentinel_escapes_the_parallel_fetch(tmp_path):
    from tests.conftest import TransportLeak

    def transport(url, headers, timeout):
        if url.endswith("/leaders"):
            return _soccer_leaders_body(1, 2, 3)
        raise TransportLeak(url)

    client = EspnClient(str(tmp_path), transport=transport)
    with pytest.raises(TransportLeak):
        client.get_player_stats(364, 2025, league_code="eng.1")


def test_the_lineup_is_the_eleven_who_started_most_in_the_last_matches(tmp_path):
    """Two completed matches: ids 1..10 started both, 11 only the latest and
    12 only the older one. The eleven are 1..11 (11 is the more recent of the
    two single starters), each with the position of his latest start."""

    def event(ident, date):
        return {
            "id": ident,
            "date": date,
            "competitions": [{"status": {"type": {"completed": True}}}],
        }

    def summary(starters, formation):
        return {
            "rosters": [
                {
                    "team": {"id": "359"},
                    "formation": formation,
                    "roster": [
                        {
                            "starter": True,
                            "athlete": {"id": str(pid)},
                            "position": {"abbreviation": pos},
                            "jersey": str(pid),
                            "formationPlace": str(k + 1),
                        }
                        for k, (pid, pos) in enumerate(starters)
                    ],
                }
            ]
        }

    bodies = {
        "schedule": {"events": [event("20", "2026-10-01"), event("10", "2026-10-08")]},
        "event=10": summary([(1, "G")] + [(i, "CM") for i in range(2, 12)], "4-4-2"),
        "event=20": summary([(1, "CD")] + [(i, "CM") for i in range(2, 11)] + [(12, "F")], "4-3-3"),
    }

    def transport(url, headers, timeout):
        key = next(k for k in bodies if k in url)
        return json.dumps(bodies[key]).encode()

    client = EspnClient(str(tmp_path), transport=transport)
    lineup = client.get_lineup(359, 2001)
    assert lineup["formation"] == "4-4-2" and lineup["event"] == "10"
    assert lineup["shape"] == "4-4-2"  # one match each in 4-4-2 and 4-3-3: the latest wins the tie
    assert [s["id"] for s in lineup["starters"]] == list(range(1, 12))
    assert lineup["starters"][0]["position"] == "G"


def test_the_lineup_takes_the_shape_used_most_lately(tmp_path):
    """Two older matches in a 5-3-2 (centre-back 12 started both, no right
    midfielder) and the latest in a 4-4-2 with 9 on the right of midfield.
    The club has played the 5-3-2 more often in its last matches, so the
    lineup is the 5-3-2's: the newer of those two matches (event 20) gives the
    places, and the eleven are the players who started them. 12 keeps the
    third centre-back's place, and the rested regular 3 keeps CD-R over the
    stand-in 13 (who started it once, against his twice)."""

    def event(ident, date):
        return {
            "id": ident,
            "date": date,
            "competitions": [{"status": {"type": {"completed": True}}}],
        }

    def summary(starters, formation):
        return {
            "rosters": [
                {
                    "team": {"id": "359"},
                    "formation": formation,
                    "roster": [
                        {
                            "starter": True,
                            "athlete": {"id": str(pid)},
                            "position": {"abbreviation": pos},
                            "jersey": str(pid),
                            "formationPlace": str(k + 1),
                        }
                        for k, (pid, pos) in enumerate(starters)
                    ],
                }
            ]
        }

    back_five = [(1, "G"), (2, "RB"), (3, "CD-R"), (12, "CD"), (4, "CD-L"), (5, "LB")]
    older = back_five + [(6, "CM"), (7, "CM"), (8, "CM"), (10, "CF-R"), (11, "CF-L")]
    latest = [
        (1, "G"),
        (2, "RB"),
        (13, "CD-R"),
        (4, "CD-L"),
        (5, "LB"),
        (6, "CM-R"),
        (7, "CM-L"),
        (8, "LM"),
        (9, "RM"),
        (10, "CF-R"),
        (11, "CF-L"),
    ]
    bodies = {
        "schedule": {
            "events": [
                event("30", "2026-09-20"),
                event("20", "2026-10-01"),
                event("10", "2026-10-08"),
            ]
        },
        "event=10": summary(latest, "4-4-2"),
        "event=20": summary(older, "5-3-2"),
        "event=30": summary(older, "5-3-2"),
    }

    def transport(url, headers, timeout):
        key = next(k for k in bodies if k in url)
        return json.dumps(bodies[key]).encode()

    lineup = EspnClient(str(tmp_path), transport=transport).get_lineup(359, 2001)
    assert lineup["formation"] == "5-3-2" and lineup["event"] == "20"
    assert [(s["id"], s["position"]) for s in lineup["starters"]] == [
        (1, "G"),
        (2, "RB"),
        (3, "CD-R"),
        (12, "CD"),
        (4, "CD-L"),
        (5, "LB"),
        (6, "CM"),
        (7, "CM"),
        (8, "CM"),
        (10, "CF-R"),
        (11, "CF-L"),
    ]
    assert [s["place"] for s in lineup["starters"]] == list(range(1, 12))


# A club's season as ESPN serves it: a team schedule with the one completed match "10" and that
# match's summary, whose `rosters` hold each side's formation and matchday squad. ESPN labels the
# places 1-11 of a 4-2-3-1 `G RB LB LM CD-R CD-L AM-R RM F AM AM-L`, so `LM` and `RM` are the two
# holding midfielders there and `AM-L` the left winger.
C4231 = ["G", "RB", "LB", "LM", "CD-R", "CD-L", "AM-R", "RM", "F", "AM", "AM-L"]
SCHEDULE = {
    "events": [
        {
            "id": "10",
            "date": "2026-10-08",
            "competitions": [{"status": {"type": {"completed": True}}}],
        }
    ]
}


def _side(team_id, ids, codes, formation, bench=()):
    """One `rosters[]` entry of a match summary: `ids` start in place order on `codes`, and the
    `bench` do not."""
    starters = [
        {
            "starter": True,
            "athlete": {"id": str(pid)},
            "position": {"abbreviation": code},
            "jersey": str(pid),
            "formationPlace": str(place),
        }
        for place, (pid, code) in enumerate(zip(ids, codes, strict=True), start=1)
    ]
    subs = [
        {
            "starter": False,
            "athlete": {"id": str(pid)},
            "position": {"abbreviation": "SUB"},
            "jersey": str(pid),
        }
        for pid in bench
    ]
    return {"team": {"id": str(team_id)}, "formation": formation, "roster": starters + subs}


def _match_routes(*sides):
    """`_routes` for a schedule with the match "10" and its summary of `sides`."""
    return {"schedule": SCHEDULE, "summary?event=10": {"rosters": list(sides)}}


def _roles(lineup):
    return {s["id"]: s["role"] for s in lineup["starters"]}


# Club 359 plays ids 1-11 in a 4-2-3-1. The ESPN squad holds the same eleven (birth dates match
# FotMob's), and FotMob lists two of them: 4 as a left winger, 11 as a holding midfielder.
CLUB = Team(id=359, name="Club")
CLUB_SQUAD = [
    Player(id=i, name=f"P{i}", birth_date=f"1990-01-{i:02d}", position="Midfielder")
    for i in range(1, 12)
]
CLUB_MATCH = _match_routes(_side(359, range(1, 12), C4231, "4-2-3-1"))
CLUB_ON_FOTMOB = {
    "leagues?id=47": {
        "table": [{"data": {"table": {"all": [{"id": 999, "name": "Club", "shortName": "Club"}]}}}]
    },
    "teams?id=999": {
        "squad": {
            "squad": [
                {
                    "title": "midfielders",
                    "members": [
                        {
                            "id": 4004,
                            "name": "P4",
                            "dateOfBirth": "1990-01-04",
                            "positionIdsDesc": "LW,LM",
                        },
                        {
                            "id": 4011,
                            "name": "P11",
                            "dateOfBirth": "1990-01-11",
                            "positionIdsDesc": "CDM,CM",
                        },
                    ],
                }
            ]
        }
    },
}


def test_both_clubs_of_one_match_share_one_summary_request(tmp_path):
    sides = [
        _side(359, range(1, 12), C4231, "4-2-3-1"),
        _side(360, range(21, 32), C4231, "4-2-3-1"),
    ]
    transport = _routes(_match_routes(*sides))
    client = EspnClient(str(tmp_path), transport=transport)
    assert client.get_lineup(359, 2001)
    assert client.get_lineup(360, 2001)
    assert sum("summary" in url for url in transport.calls) == 1


def test_the_lineup_places_starters_by_fotmob_positions(tmp_path):
    transport = _routes({**CLUB_MATCH, **CLUB_ON_FOTMOB})
    lineup = EspnClient(str(tmp_path), transport=transport).get_lineup(
        359, 2001, squad=CLUB_SQUAD, team=CLUB
    )
    role = _roles(lineup)
    assert len(lineup["starters"]) == 11
    # 11 started on the left wing but FotMob lists him as a holding midfielder, 4 the reverse.
    assert (role[11], role[4]) == ("CDM", "LW")
    # One table request: the check before the lookup caches the table, and the lookup reads it.
    assert sum("leagues?id=47" in url for url in transport.calls) == 1


def test_without_fotmob_the_lineup_says_so_and_places_by_codes(tmp_path):
    messages = []
    client = EspnClient(str(tmp_path), on_status=messages.append, transport=_routes(CLUB_MATCH))
    lineup = client.get_lineup(359, 2001, squad=CLUB_SQUAD, team=CLUB)
    role = _roles(lineup)
    assert (role[11], role[4]) == ("LW", "CDM")
    assert any("no FotMob positions" in message for message in messages)


def test_a_fotmob_table_that_breaks_the_match_costs_only_the_positions(tmp_path):
    # `headshots._find_team` raises on a table row with neither a name nor a short name.
    nameless = {"table": [{"data": {"table": {"all": [{"id": 5}]}}}]}
    messages = []
    transport = _routes({**CLUB_MATCH, "leagues?id=47": nameless})
    client = EspnClient(str(tmp_path), on_status=messages.append, transport=transport)
    lineup = client.get_lineup(359, 2001, squad=CLUB_SQUAD, team=CLUB)
    role = _roles(lineup)
    assert (role[11], role[4]) == ("LW", "CDM")
    assert any("no FotMob positions" in message for message in messages)


def test_the_network_guard_sentinel_escapes_the_fotmob_lookup(tmp_path):
    from tests.conftest import TransportLeak

    espn = _routes(CLUB_MATCH)

    def transport(url, headers, timeout):
        if "fotmob" in url:
            raise TransportLeak(url)
        return espn(url, headers, timeout)

    client = EspnClient(str(tmp_path), transport=transport)
    with pytest.raises(TransportLeak):
        client.get_lineup(359, 2001, squad=CLUB_SQUAD, team=CLUB)


def test_a_league_whose_fotmob_table_is_empty_is_asked_for_it_once(tmp_path):
    # With FotMob down each failing request waits out the transport's timeout, and a league has
    # a score of clubs.
    rival = Team(id=360, name="Rival")
    rival_squad = [Player(id=i, name=f"Q{i}", position="Midfielder") for i in range(21, 32)]
    sides = [
        _side(359, range(1, 12), C4231, "4-2-3-1"),
        _side(360, range(21, 32), C4231, "4-2-3-1"),
    ]
    transport = _routes(_match_routes(*sides))
    messages = []
    client = EspnClient(str(tmp_path), on_status=messages.append, transport=transport)
    assert client.get_lineup(359, 2001, squad=CLUB_SQUAD, team=CLUB)
    assert client.get_lineup(360, 2001, squad=rival_squad, team=rival)
    assert sum("leagues?id=" in url for url in transport.calls) == 1
    assert [m for m in messages if "no FotMob positions" in m] == [
        "Club: no FotMob positions, placing by ESPN position codes",
        "Rival: no FotMob positions, placing by ESPN position codes",
    ]


def test_fotmob_is_cached_per_season(tmp_path):
    # Neither FotMob request takes a season, so it reaches the cache keys: a season cached once
    # must not answer for the next one.
    transport = _routes({**CLUB_MATCH, **CLUB_ON_FOTMOB})
    for season in (2026, 2027):
        client = EspnClient(str(tmp_path), transport=transport)
        lineup = client.get_lineup(359, 2001, squad=CLUB_SQUAD, team=CLUB, season=season)
        assert _roles(lineup)[11] == "CDM"
    assert (tmp_path / "fotmob_teams_2001_2026.json").exists()
    assert (tmp_path / "fotmob_squad_999_2026.json").exists()
    assert sum("leagues?id=47" in url for url in transport.calls) == 2
    assert sum("teams?id=999" in url for url in transport.calls) == 2


def test_fotmob_is_asked_only_when_both_the_team_and_the_squad_are_given(tmp_path):
    transport = _routes({**CLUB_MATCH, **CLUB_ON_FOTMOB})
    client = EspnClient(str(tmp_path), transport=transport)
    for squad, team in ((None, CLUB), ([], CLUB), (CLUB_SQUAD, None)):
        assert client.get_lineup(359, 2001, squad=squad, team=team)
    assert not any("fotmob" in url for url in transport.calls)


def test_the_squad_keeps_a_departed_player_out_and_a_benched_keeper_in(tmp_path):
    # 1, the keeper who started, has left the club; 12 sat on the bench and is a goalkeeper.
    side = _side(359, range(1, 12), C4231, "4-2-3-1", bench=[12])
    squad = [Player(id=i, name=f"P{i}", position="Midfielder") for i in range(2, 12)]
    squad.append(Player(id=12, name="P12", position="Goalkeeper"))
    client = EspnClient(str(tmp_path), transport=_routes(_match_routes(side)))
    lineup = client.get_lineup(359, 2001, squad=squad)
    assert sorted(s["id"] for s in lineup["starters"]) == list(range(2, 13))
    assert lineup["starters"][0]["id"] == 12 and lineup["starters"][0]["role"] == "GK"


def test_a_matchday_holds_both_sides_whole_and_is_cached_under_its_own_key(tmp_path):
    sides = [
        _side(359, range(1, 12), C4231, "4-2-3-1", bench=[12]),
        _side(360, range(21, 32), C4231, None),
    ]
    client = EspnClient(str(tmp_path), transport=_routes(_match_routes(*sides)))
    day = client._matchday("eng.1", "10")
    assert sorted(day) == ["359", "360"]
    assert day["359"]["formation"] == "4-2-3-1"
    assert day["359"]["roster"][0] == [1, True, "G", 1, "1"]  # id, started, code, place, jersey
    assert day["359"]["roster"][-1] == [12, False, "SUB", 0, "12"]
    assert len(day["360"]["roster"]) == 11
    assert day["360"]["formation"] == ""  # a null formation is stored as text
    cached = json.loads((tmp_path / "espn_matchday_eng.1_10.json").read_text())
    assert cached == day


def test_a_matchday_without_squads_is_not_cached(tmp_path):
    transport = _routes({"summary": {"rosters": []}})
    client = EspnClient(str(tmp_path), transport=transport)
    assert client._matchday("eng.1", "10") == {}
    assert client._matchday("eng.1", "10") == {}
    assert len(transport.calls) == 2
    assert list(tmp_path.iterdir()) == []


def test_a_summary_espn_breaks_costs_that_match_only(tmp_path):
    # The opponent's side of the newest match, 10, has an athlete id that is no number. The
    # lineup comes from match 20, and 10 is not cached, so the next run asks for it again.
    broken = _side(360, range(21, 32), C4231, "4-2-3-1")
    broken["roster"][0]["athlete"]["id"] = "x"
    older = {**SCHEDULE["events"][0], "id": "20", "date": "2026-10-01"}
    routes = {
        "schedule": {"events": [*SCHEDULE["events"], older]},
        "summary?event=10": {"rosters": [_side(359, range(1, 12), C4231, "4-2-3-1"), broken]},
        "summary?event=20": {"rosters": [_side(359, range(1, 12), C4231, "4-2-3-1")]},
    }
    lineup = EspnClient(str(tmp_path), transport=_routes(routes)).get_lineup(359, 2001)
    assert lineup["event"] == "20"
    assert not (tmp_path / "espn_matchday_eng.1_10.json").exists()


def test_the_network_guard_sentinel_escapes_the_summary_guard(tmp_path):
    from tests.conftest import TransportLeak

    espn = _routes(CLUB_MATCH)

    def transport(url, headers, timeout):
        if "summary" in url:
            raise TransportLeak(url)
        return espn(url, headers, timeout)

    with pytest.raises(TransportLeak):
        EspnClient(str(tmp_path), transport=transport).get_lineup(359, 2001)


def test_a_failed_schedule_has_no_lineup(tmp_path):
    def transport(url, headers, timeout):
        raise OSError("offline")

    assert EspnClient(str(tmp_path), transport=transport).get_lineup(359, 2001) is None


def test_a_club_with_no_match_played_has_no_lineup_and_asks_fotmob_nothing(tmp_path):
    transport = _routes({"schedule": {"events": []}, **CLUB_ON_FOTMOB})
    messages = []
    client = EspnClient(str(tmp_path), on_status=messages.append, transport=transport)
    assert client.get_lineup(359, 2001, squad=CLUB_SQUAD, team=CLUB) is None
    assert not any("fotmob" in url for url in transport.calls)
    assert not any("no FotMob positions" in message for message in messages)


def test_default_season_follows_each_leagues_calendar():
    from datetime import date

    from retro_roster_patcher.sports.espn import default_season

    # August-to-May leagues are named by their start year: in March 2026 the
    # season with games is 2025-26, from August it is 2026-27.
    assert default_season("eng.1", date(2026, 3, 10)) == 2025
    assert default_season("eng.1", date(2026, 8, 20)) == 2026
    assert default_season("UEFA.CHAMPIONS", date(2026, 7, 1)) == 2025
    # Calendar-year leagues are named by that year, once it has games.
    assert default_season("bra.1", date(2026, 5, 1)) == 2026
    assert default_season("bra.1", date(2026, 1, 15)) == 2025
    assert default_season("usa.1", date(2026, 10, 22)) == 2026


# MLB season lines and lineups, from the core API.


def _url_transport(bodies):
    """Serve the body whose key is in the requested URL, `{}` otherwise."""

    def transport(url, headers, timeout):
        transport.calls.append(url)
        return next((body for key, body in bodies.items() if key in url), b"{}")

    transport.calls = []
    return transport


def test_an_athletes_line_is_kept_by_category_with_the_first_repeat_winning(tmp_path):
    body = json.dumps(
        {
            "splits": {
                "categories": [
                    {
                        "name": "pitching",
                        "stats": [
                            {"abbreviation": "ER", "value": 39},
                            {"abbreviation": "ER", "value": 55},
                            {"abbreviation": "IP", "value": 162.2},
                        ],
                    },
                    {"name": "batting", "stats": [{"abbreviation": "AVG", "value": 0.2}]},
                ]
            }
        }
    ).encode()
    transport = _url_transport({"/athletes/30948/statistics": body})
    client = EspnClient(str(tmp_path), transport=transport)
    line = client.get_baseball_athlete_stats(30948, 2026)
    assert line == {"pitching": {"ER": 39.0, "IP": 162.2}, "batting": {"AVG": 0.2}}
    assert "/seasons/2026/types/2/athletes/30948/statistics" in transport.calls[0]
    # Cached: a second ask makes no request.
    assert client.get_baseball_athlete_stats(30948, 2026) == line
    assert len(transport.calls) == 1


def test_a_batters_season_line_carries_his_fielding_and_splits(tmp_path):
    stats = json.dumps(
        {
            "splits": {
                "categories": [
                    {
                        "name": "batting",
                        "stats": [{"abbreviation": "GP", "name": "gamesPlayed", "value": 150}],
                    },
                    {
                        "name": "fielding",
                        "stats": [
                            {"abbreviation": "PO", "name": "pickoffs", "value": 0},
                            {"abbreviation": "PO", "name": "putouts", "value": 280},
                        ],
                    },
                ]
            }
        }
    ).encode()
    splits = json.dumps(
        {
            "labels": ["AB", "H", "AVG"],
            "splitCategories": [
                {"splits": [{"displayName": "vs. Left", "stats": ["120", "40", ".333"]}]},
                {
                    "splits": [
                        {"displayName": "As RF", "stats": ["400", "100", ".250"]},
                        {"displayName": "Home", "stats": ["250", "70", ".280"]},
                    ]
                },
            ],
        }
    ).encode()
    transport = _url_transport({"/athletes/7/statistics": stats, "/athletes/7/splits": splits})
    client = EspnClient(str(tmp_path), transport=transport)
    line = client._season_line("baseball", Player(id=7, name="X", position="RF"), 2025)
    assert line["GP"] == 150.0 and line["gamesPlayed"] == 150.0
    assert line["fielding.putouts"] == 280.0 and line["fielding.pickoffs"] == 0.0
    assert "fielding.PO" not in line
    assert (line["vsL.AB"], line["vsL.H"], line["vsL.AVG"]) == (120.0, 40.0, 0.333)
    assert line["pos.RF"] == 400.0
    assert not any(key.startswith("Home") for key in line)


def test_a_pitchers_splits_by_hand_are_the_batting_line_against_him(tmp_path):
    """His document is labelled for his pitching line; the Right / Left
    category names its own labels."""
    splits = json.dumps(
        {
            "labels": ["ERA", "W", "L"],
            "extraPlayerPageAthleteSplits": {"batting": {"labels": ["AB", "H", "SO"]}},
            "splitCategories": [
                {
                    "name": "split",
                    "splits": [{"displayName": "All Splits", "stats": ["2.76", "7", "4"]}],
                },
                {
                    "name": "byRightLeft",
                    "extraAthleteSplitsType": "batting",
                    "splits": [
                        {"displayName": "vs. Left", "stats": ["190", "35", "69"]},
                        {"displayName": "vs. Right", "stats": ["201", "40", "63"]},
                    ],
                },
            ],
        }
    ).encode()
    client = EspnClient(str(tmp_path), transport=_url_transport({"/athletes/9/splits": splits}))
    figures = client.get_baseball_splits(9, 2025)
    assert figures["All Splits"] == {"ERA": 2.76, "W": 7.0, "L": 4.0}
    assert figures["vs. Left"] == {"AB": 190.0, "H": 35.0, "SO": 69.0}
    assert figures["vs. Right"]["SO"] == 63.0


def test_a_season_line_carries_the_career(tmp_path):
    def document(games, innings):
        stats = [{"abbreviation": "GP", "value": games}, {"abbreviation": "IP", "value": innings}]
        return json.dumps(
            {"splits": {"categories": [{"name": "pitching", "stats": stats}]}}
        ).encode()

    transport = _url_transport(
        {
            "/seasons/2025/types/2/athletes/9/statistics": document(19, 107.2),
            "/mlb/athletes/9/statistics": document(96, 523.1),
        }
    )
    client = EspnClient(str(tmp_path), transport=transport)
    line = client._season_line("baseball", Player(id=9, name="X", position="SP"), 2025)
    assert (line["GP"], line["IP"]) == (19.0, 107.2)
    assert (line["career.GP"], line["career.IP"]) == (96.0, 523.1)
    assert client.get_baseball_career(9, 2025)["pitching"]["GP"] == 96.0


def _game(*starters):
    """A competitor roster: (player id, batOrder, starter) per entry."""
    return json.dumps(
        {
            "entries": [
                {"playerId": pid, "batOrder": order, "starter": starter}
                for pid, order, starter in starters
            ]
        }
    ).encode()


def test_a_lineup_averages_where_each_starter_batted_lately(tmp_path):
    events = json.dumps(
        {"items": [{"$ref": f"http://x/events/{n}?lang=en"} for n in range(100, 112)]}
    ).encode()
    bodies = {"/teams/15/events": events}
    for n in range(100, 112):
        # Player 7 leads off in the last two games, bats 5th before; player 8
        # bats 2nd in the odd-numbered games and comes off the bench in the
        # others; a substitute (not a starter) and a pitcher (spot 0) never
        # count.
        lead = 1 if n >= 110 else 5
        bodies[f"/events/{n}/"] = _game(
            (7, lead, True), (8, 2, n % 2 == 1), (9, 1, False), (10, 0, True)
        )
    client = EspnClient(str(tmp_path), transport=_url_transport(bodies))
    lineup = client.get_baseball_lineup(15, 2026, today=date(2026, 10, 23))
    # The last ten games: 102-111, eight with 7 batting 5th and two leading off.
    assert lineup == [
        {"id": 8, "order": 2.0, "starts": 5},
        {"id": 7, "order": 4.2, "starts": 10},
    ]


def test_a_lineup_asks_only_for_games_up_to_today(tmp_path):
    transport = _url_transport({})
    client = EspnClient(str(tmp_path), transport=transport)
    client.get_baseball_lineup(15, 2026, today=date(2026, 7, 4))
    assert transport.calls == [
        "https://sports.core.api.espn.com/v2/sports/baseball/leagues/mlb/seasons/2026/types/2"
        "/teams/15/events?limit=200&dates=20260101-20260704"
    ]


def test_a_season_not_started_has_no_lineup_and_asks_nothing(tmp_path):
    transport = _url_transport({})
    client = EspnClient(str(tmp_path), transport=transport)
    assert client.get_baseball_lineup(15, 2027, today=date(2026, 10, 23)) == []
    assert transport.calls == []


# -- the club fill's plumbing: get_team, league_id_of, the European leagues --------------

TEAM_URL = "https://site.api.espn.com/apis/site/v2/sports/soccer/all/teams/132"
BAYERN = {
    "team": {
        "id": "132",
        "displayName": "Bayern Munich",
        "shortDisplayName": "Bayern",
        "abbreviation": "MUN",
        "color": "dc052d",
        "alternateColor": "1a1a1a",
        "logos": [{"href": "https://a.espncdn.com/i/teamlogos/soccer/500/132.png"}],
        "defaultLeague": {"slug": "ger.1"},
    }
}


def test_get_team_gives_the_team_and_its_default_league_once(tmp_path):
    transport = _body_transport(json.dumps(BAYERN).encode())
    client = EspnClient(str(tmp_path), transport=transport)
    team, slug = client.get_team(132, 2026)
    assert (team.id, team.name, team.code, team.color, slug) == (
        132,
        "Bayern Munich",
        "MUN",
        "dc052d",
        "ger.1",
    )
    assert team.logo_url.endswith("/132.png")
    assert client.get_team(132, 2026) == (team, slug)
    assert transport.calls == [TEAM_URL]


@pytest.mark.parametrize("body", [{}, {"team": {"id": "9"}}], ids=["no team", "no league"])
def test_get_team_without_a_team_or_a_league_is_none_and_not_cached(tmp_path, body):
    transport = _body_transport(json.dumps(body).encode())
    client = EspnClient(str(tmp_path), transport=transport)
    assert client.get_team(9) is None and client.get_team(9) is None
    assert len(transport.calls) == 2


def test_league_id_of_reads_any_case_and_knows_the_european_leagues():
    assert espn.league_id_of("uefa.champions") == 2008  # registered as UEFA.CHAMPIONS
    assert espn.league_id_of("ger.1") == 2003
    assert [espn.league_id_of(c) for c in ("uefa.europa", "uefa.europa.conf", "eng.2")] == [
        2022,
        2023,
        2032,
    ]
    assert espn.league_id_of("cze.1") is None


def test_the_league_ids_only_grow():
    ids = [item["id"] for item in espn.ESPN_LEAGUES]
    assert ids == list(range(2001, 2033))


def test_the_norwegian_season_is_the_calendar_year():
    assert espn.default_season("nor.1", date(2026, 4, 1)) == 2026
    assert espn.default_season("bel.1", date(2026, 4, 1)) == 2025


def test_the_group_stage_is_read_off_the_standings_group_by_group(tmp_path):
    def group(*ids):
        return {"standings": {"entries": [{"team": {"id": i}} if i else {"team": {}} for i in ids]}}

    # The Copa Libertadores' standings, trimmed: two groups of two.
    body = json.dumps({"children": [group("8", "819"), group("2684", "")]}).encode()

    def transport(url, headers, timeout):
        transport.calls.append(url)
        return body

    transport.calls = []
    client = EspnClient(str(tmp_path), transport=transport)
    assert client.get_group_teams(2009, 2026) == [8, 819, 2684]
    assert transport.calls == [
        "https://site.api.espn.com/apis/v2/sports/soccer/conmebol.libertadores/standings?season=2026"
    ]
    assert client.get_group_teams(2009, 2026) == [8, 819, 2684] and len(transport.calls) == 1


def test_season_line_is_pure():
    from retro_roster_patcher.sports.espn import season_line

    cats = {
        "batting": {"AVG": 0.3, "atBats": 100.0},
        "pitching": {"ERA": 3.0},
        "fielding": {"PO": 5.0, "putouts": 5.0},
    }
    splits = {"vs. Left": {"AB": 40.0}, "As 2B": {"AB": 60.0}}
    career = {"batting": {"GP": 500.0, "OPS": 0.8}}
    line = season_line(cats, splits, career, pitcher=False)
    assert line["AVG"] == 0.3 and line["fielding.putouts"] == 5.0 and "fielding.PO" not in line
    assert line["vsL.AB"] == 40.0 and line["pos.2B"] == 60.0
    assert line["career.GP"] == 500.0 and "career.OPS" not in line
    assert season_line(cats, {}, {}, pitcher=True) == {"ERA": 3.0, "fielding.putouts": 5.0}
    assert season_line({"fielding": {"putouts": 1.0}}, splits, career, pitcher=False) == {}
