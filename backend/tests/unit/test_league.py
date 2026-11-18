import httpx
import pytest

from app.data.league import SleeperLeagueClient, SleeperUserNotFound, players_owned_by
from tests.fakes import LEAGUE_IDS, ROSTERS, USER_SLEEPER_ID, league_routes, sleeper_client

MINE, CO_OWNED, SOMEONE_ELSES, ORPHANED = ROSTERS


def test_owned_players_come_from_rosters_the_user_owns_or_co_owns():
    # Sleeper's `players` already includes IR (`reserve`) and `taxi` players.
    assert players_owned_by(ROSTERS, USER_SLEEPER_ID) == set(MINE["players"]) | set(CO_OWNED["players"])


def test_user_without_a_roster_owns_nothing():
    assert players_owned_by(ROSTERS, "999") == set()


def test_owned_roster_with_null_players_owns_nothing():
    # A league slot before its draft has `players: null`.
    empty = {"owner_id": USER_SLEEPER_ID, "co_owners": None, "players": None}
    assert players_owned_by([empty], USER_SLEEPER_ID) == set()


def test_client_follows_user_leagues_rosters_chain():
    requests = []
    client = SleeperLeagueClient(sleeper_client(league_routes(), requests), timeout=7.5)

    owned = client.owned_players("ally_ff", season=2026)

    assert owned.user_id == USER_SLEEPER_ID
    assert owned.league_ids == LEAGUE_IDS[:1]
    assert owned.player_ids == set(MINE["players"]) | set(CO_OWNED["players"])
    assert [str(r.url) for r in requests] == [
        "https://api.sleeper.app/v1/user/ally_ff",
        f"https://api.sleeper.app/v1/user/{USER_SLEEPER_ID}/leagues/nfl/2026",
        f"https://api.sleeper.app/v1/league/{LEAGUE_IDS[0]}/rosters",
    ]
    assert all(r.extensions["timeout"] == httpx.Timeout(7.5).as_dict() for r in requests)


def test_players_in_several_leagues_are_counted_once():
    requests = []
    client = SleeperLeagueClient(sleeper_client(league_routes(league_ids=LEAGUE_IDS), requests))
    owned = client.owned_players("ally_ff", season=2026)
    assert owned.league_ids == LEAGUE_IDS
    assert owned.player_ids == set(MINE["players"]) | set(CO_OWNED["players"])
    assert sum("/rosters" in str(r.url) for r in requests) == 2


def test_unknown_username_raises():
    # Sleeper answers an unknown username with 200 and a JSON null body.
    client = SleeperLeagueClient(sleeper_client({"/v1/user/nobody": None}))
    with pytest.raises(SleeperUserNotFound):
        client.owned_players("nobody", season=2026)


def test_user_with_no_leagues_owns_nothing():
    routes = league_routes(league_ids=[])
    owned = SleeperLeagueClient(sleeper_client(routes)).owned_players("ally_ff", season=2026)
    assert (owned.league_ids, owned.player_ids) == ([], set())
