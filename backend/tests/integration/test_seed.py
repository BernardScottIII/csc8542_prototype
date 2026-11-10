import pytest

from app.data.config import Settings
from app.data.repository import FollowRepository, create_session_factory
from app.data.seed import main, seed_users


@pytest.fixture
def db_path(tmp_path):
    return tmp_path / "seed.db"


@pytest.fixture
def repo(db_path):
    with create_session_factory(db_path)() as session:
        yield FollowRepository(session)


def test_seed_users_creates_mailpit_safe_users(repo):
    users = seed_users(repo, 3)
    assert [u.email for u in users] == ["user1@example.test", "user2@example.test", "user3@example.test"]
    assert [u.display_name for u in users] == ["User 1", "User 2", "User 3"]


def test_seed_users_is_idempotent(repo):
    first = seed_users(repo, 2)
    second = seed_users(repo, 3)
    assert [u.id for u in second[:2]] == [u.id for u in first]
    assert len({u.id for u in second}) == 3


def test_seed_users_follow_given_players(repo):
    users = seed_users(repo, 2, follow=["9509", "4866"])
    for user in users:
        assert repo.follows_of(user.id) == {"9509": "manual", "4866": "manual"}


def test_main_seeds_the_configured_database(db_path, repo, capsys):
    assert main(["--users", "2", "--follow", "9509,4866"], Settings(sqlite_path=str(db_path))) == 0
    assert repo.followers_of("4866")[1].email == "user2@example.test"
    assert "Seeded 2 users" in capsys.readouterr().out