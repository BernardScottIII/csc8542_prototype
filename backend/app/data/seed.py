"""Create test users with Mailpit-safe emails for demos and load tests.

Run from backend/: python -m app.data.seed --users 10 --follow 9509,4866,5892
"""

from __future__ import annotations

import argparse
from collections.abc import Iterable, Sequence

from app.data.config import Settings
from app.data.repository import FollowRepository, User, create_session_factory


def seed_users(repo: FollowRepository, count: int, follow: Iterable[str] = ()) -> list[User]:
    """user1..userN@example.test, each following `follow`. Safe to re-run."""
    player_ids = list(follow)
    users = []
    for n in range(1, count + 1):
        email = f"user{n}@example.test"
        user = repo.get_user_by_email(email) or repo.create_user(email, f"User {n}")
        for player_id in player_ids:
            repo.follow(user.id, player_id)
        users.append(user)
    return users


def main(argv: Sequence[str] | None = None, settings: Settings | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--users", type=int, default=1, help="number of users (e.g. 1, 10, 100)")
    parser.add_argument("--follow", default="", help="comma-separated Sleeper player IDs")
    args = parser.parse_args(argv)
    settings = settings or Settings.from_env()
    follow = [player_id for player_id in args.follow.split(",") if player_id]

    with create_session_factory(settings.sqlite_path)() as session:
        users = seed_users(FollowRepository(session), args.users, follow)
    print(f"Seeded {len(users)} users into {settings.sqlite_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
