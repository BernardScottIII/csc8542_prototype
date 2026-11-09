"""SQLite users and follows (SQLAlchemy 2.x). The session is injected."""

from __future__ import annotations

from collections.abc import Set
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import DateTime, ForeignKey, create_engine, delete, select
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, sessionmaker

from app.data.contracts import Follower


def _now() -> datetime:
    return datetime.now(UTC)


class Base(DeclarativeBase):
    pass


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(unique=True)
    display_name: Mapped[str]
    sleeper_username: Mapped[str | None]
    sleeper_user_id: Mapped[int | None]
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class Follow(Base):
    __tablename__ = "follows"

    # The composite primary key is the UNIQUE(user_id, sleeper_player_id) constraint.
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), primary_key=True)
    sleeper_player_id: Mapped[str] = mapped_column(primary_key=True)
    source: Mapped[str]                      # "manual" or "sleeper"
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


@dataclass(frozen=True)
class SyncResult:
    added: int
    removed: int


def create_session_factory(sqlite_path: str | Path) -> sessionmaker[Session]:
    """Create the SQLite file (and its folder) and tables if needed."""
    path = Path(sqlite_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    engine = create_engine(f"sqlite:///{path}")
    Base.metadata.create_all(engine)
    return sessionmaker(engine, expire_on_commit=False)


class FollowRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    def create_user(self, email: str, display_name: str) -> User:
        user = User(email=email, display_name=display_name)
        self.session.add(user)
        self.session.commit()
        return user

    def get_user(self, user_id: int) -> User | None:
        return self.session.get(User, user_id)

    def get_user_by_email(self, email: str) -> User | None:
        return self.session.scalar(select(User).where(User.email == email))

    def set_sleeper_account(self, user_id: int, username: str, sleeper_user_id: str) -> None:
        user = self.session.get_one(User, user_id)
        user.sleeper_username = username
        user.sleeper_user_id = sleeper_user_id
        self.session.commit()

    def follow(self, user_id: int, player_id: str) -> None:
        """Manual follow. Idempotent; upgrades an imported follow so re-syncs keep it."""
        row = self.session.get(Follow, (user_id, player_id))
        if row is None:
            self.session.add(Follow(user_id=user_id, sleeper_player_id=player_id, source="manual"))
        else:
            row.source = "manual"
        self.session.commit()

    def unfollow(self, user_id: int, player_id: str) -> bool:
        result = self.session.execute(
            delete(Follow).where(Follow.user_id == user_id, Follow.sleeper_player_id == player_id)
        )
        self.session.commit()
        return result.rowcount > 0

    def follows_of(self, user_id: int) -> dict[str, str]:
        """player_id -> source for one user."""
        rows = self.session.scalars(select(Follow).where(Follow.user_id == user_id))
        return {row.sleeper_player_id: row.source for row in rows}

    def followed_player_ids(self) -> set[str]:
        return set(self.session.scalars(select(Follow.sleeper_player_id).distinct()))

    def followers_of(self, player_id: str) -> list[Follower]:
        users = self.session.scalars(
            select(User)
            .join(Follow, Follow.user_id == User.id)
            .where(Follow.sleeper_player_id == player_id)
            .order_by(User.id)
        )
        return [Follower(user_id=u.id, email=u.email, display_name=u.display_name) for u in users]

    def sync_sleeper_follows(self, user_id: int, player_ids: Set[str]) -> SyncResult:
        """Make this user's imported follows match player_ids; manual follows are never touched."""
        existing = {
            row.sleeper_player_id: row
            for row in self.session.scalars(select(Follow).where(Follow.user_id == user_id))
        }
        new_ids = player_ids - existing.keys()
        stale = [
            row for player_id, row in existing.items()
            if row.source == "sleeper" and player_id not in player_ids
        ]
        for player_id in new_ids:
            self.session.add(Follow(user_id=user_id, sleeper_player_id=player_id, source="sleeper"))
        for row in stale:
            self.session.delete(row)
        self.session.commit()
        return SyncResult(added=len(new_ids), removed=len(stale))