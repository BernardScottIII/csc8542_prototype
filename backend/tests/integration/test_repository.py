import pytest
from sqlalchemy import insert
from sqlalchemy.exc import IntegrityError

from app.data.contracts import Follower
from app.data.repository import Follow, FollowRepository, create_session_factory


@pytest.fixture
def session_factory(tmp_path):
    return create_session_factory(tmp_path / "test.db")


@pytest.fixture
def repo(session_factory):
    with session_factory() as session:
        yield FollowRepository(session)


@pytest.fixture
def ally(repo):
    return repo.create_user("ally@example.test", "Ally")


def test_create_and_get_user(repo, ally):
    found = repo.get_user(ally.id)
    assert (found.email, found.display_name, found.sleeper_username) == ("ally@example.test", "Ally", None)
    assert repo.get_user(ally.id + 1) is None
    assert repo.get_user_by_email("ally@example.test").id == ally.id
    assert repo.get_user_by_email("nobody@example.test") is None


def test_duplicate_email_rejected(repo, ally):
    with pytest.raises(IntegrityError):
        repo.create_user("ally@example.test", "Someone Else")


def test_creates_database_folder(tmp_path):
    create_session_factory(tmp_path / "data" / "app.db")
    assert (tmp_path / "data" / "app.db").exists()


def test_follow_and_unfollow(repo, ally):
    repo.follow(ally.id, "4866")
    repo.follow(ally.id, "PHI")
    assert repo.follows_of(ally.id) == {"4866": "manual", "PHI": "manual"}
    assert repo.unfollow(ally.id, "4866") is True
    assert repo.unfollow(ally.id, "4866") is False
    assert repo.follows_of(ally.id) == {"PHI": "manual"}


def test_follow_twice_keeps_one_row_and_database_enforces_uniqueness(repo, ally):
    repo.follow(ally.id, "4866")
    repo.follow(ally.id, "4866")
    assert repo.follows_of(ally.id) == {"4866": "manual"}
    with pytest.raises(IntegrityError):
        repo.session.execute(
            insert(Follow).values(user_id=ally.id, sleeper_player_id="4866", source="manual")
        )


def test_followed_player_ids_across_users(repo, ally):
    sam = repo.create_user("sam@example.test", "Sam")
    repo.follow(ally.id, "4866")
    repo.follow(sam.id, "4866")
    repo.follow(sam.id, "9509")
    assert repo.followed_player_ids() == {"4866", "9509"}


def test_followers_of_returns_contract_followers(repo, ally):
    sam = repo.create_user("sam@example.test", "Sam")
    repo.follow(ally.id, "4866")
    repo.follow(sam.id, "4866")
    repo.follow(sam.id, "9509")
    assert repo.followers_of("4866") == [
        Follower(user_id=ally.id, email="ally@example.test", display_name="Ally"),
        Follower(user_id=sam.id, email="sam@example.test", display_name="Sam"),
    ]
    assert repo.followers_of("PHI") == []


def test_sync_sleeper_follows_adds_and_removes_only_sleeper_rows(repo, ally):
    repo.follow(ally.id, "4866")                      # manual, also on the roster
    repo.follow(ally.id, "PHI")                       # manual, not on the roster
    repo.sync_sleeper_follows(ally.id, {"9509", "4881"})

    result = repo.sync_sleeper_follows(ally.id, {"9509", "4866", "5892"})

    assert (result.added, result.removed) == (1, 1)   # +5892, -4881
    assert repo.follows_of(ally.id) == {
        "4866": "manual", "PHI": "manual", "9509": "sleeper", "5892": "sleeper",
    }


def test_sync_sleeper_follows_is_idempotent(repo, ally):
    repo.sync_sleeper_follows(ally.id, {"9509", "4881"})
    result = repo.sync_sleeper_follows(ally.id, {"9509", "4881"})
    assert (result.added, result.removed) == (0, 0)
    assert repo.follows_of(ally.id) == {"9509": "sleeper", "4881": "sleeper"}


def test_manual_follow_of_a_sleeper_player_survives_later_sync(repo, ally):
    repo.sync_sleeper_follows(ally.id, {"9509"})
    repo.follow(ally.id, "9509")                      # user also follows by hand
    repo.sync_sleeper_follows(ally.id, set())         # player leaves the roster
    assert repo.follows_of(ally.id) == {"9509": "manual"}


def test_set_sleeper_account(repo, ally):
    repo.set_sleeper_account(ally.id, "ally_ff", "123456789")
    found = repo.get_user(ally.id)
    assert (found.sleeper_username, found.sleeper_user_id) == ("ally_ff", "123456789")
