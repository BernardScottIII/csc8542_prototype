import pytest

from app.data.league import ImportResult, SleeperLeagueClient, import_sleeper_follows
from app.data.repository import FollowRepository, create_session_factory
from tests.fakes import OWNED_PLAYER_IDS, ROSTERS, USER_SLEEPER_ID, league_routes, sleeper_client

ON_MY_ROSTER = ROSTERS[0]["players"][0]


@pytest.fixture
def repo(tmp_path):
    with create_session_factory(tmp_path / "test.db")() as session:
        yield FollowRepository(session)


@pytest.fixture
def league_client():
    return SleeperLeagueClient(sleeper_client(league_routes()))


def test_import_stores_account_and_syncs_follows(repo, league_client):
    user = repo.create_user("ally@example.test", "Ally")
    repo.follow(user.id, ON_MY_ROSTER)                 # manual follow, also on the roster

    result = import_sleeper_follows(repo, league_client, user.id, "ally_ff", season=2026)

    assert result == ImportResult(leagues=1, players_imported=len(OWNED_PLAYER_IDS) - 1, players_removed=0)
    found = repo.get_user(user.id)
    assert (found.sleeper_username, found.sleeper_user_id) == ("ally_ff", USER_SLEEPER_ID)
    assert repo.follows_of(user.id) == {pid: "sleeper" for pid in OWNED_PLAYER_IDS} | {ON_MY_ROSTER: "manual"}


def test_reimport_changes_nothing(repo, league_client):
    user = repo.create_user("ally@example.test", "Ally")
    import_sleeper_follows(repo, league_client, user.id, "ally_ff", season=2026)
    result = import_sleeper_follows(repo, league_client, user.id, "ally_ff", season=2026)
    assert result == ImportResult(leagues=1, players_imported=0, players_removed=0)