"""Shapes core reads from data/ and the job format core uses internally.

The stream/key names mirror ``app/data/contracts.py`` on the data branch.
Models here ignore extra fields so core only depends on what it uses.
"""

import uuid
from datetime import UTC, datetime

from pydantic import BaseModel, ConfigDict, Field

# Owned by data/ (mirrored, do not change without data/).
INJURY_STREAM = "events:injury"
CONTEXT_KEY_PREFIX = "context:injury:"
CONTEXT_TTL_SECONDS = 24 * 60 * 60

# Owned by core/.
CORE_GROUP = "core"
NOTIFY_QUEUE = "notify:queue"
NOTIFY_DEAD = "notify:dead"


def context_key(event_id: str) -> str:
    return f"{CONTEXT_KEY_PREFIX}{event_id}"


def utcnow() -> datetime:
    return datetime.now(UTC)


class _In(BaseModel):
    model_config = ConfigDict(extra="ignore", frozen=True)


class Follower(_In):
    user_id: int
    email: str
    display_name: str


class PlayerRef(_In):
    id: str
    name: str
    team: str | None = None
    position: str | None = None


class Change(_In):
    old: str | None = None
    new: str | None = None


class InjuryDetails(_In):
    status: str | None = None
    roster_status: str | None = None
    body_part: str | None = None
    notes: str | None = None
    news_updated: str | None = None     # ISO timestamp, passed to summary/ as-is


class Article(_In):
    title: str
    source: str
    published_at: str | None = None     # ISO timestamp, passed to summary/ as-is
    content: str


class InjuryContext(_In):
    event_id: str
    detected_at: datetime
    player: PlayerRef
    change: Change
    injury: InjuryDetails | None = None
    articles: list[Article] = Field(default_factory=list)
    followers: list[Follower] = Field(default_factory=list)


class NotificationJob(BaseModel):
    job_id: str = Field(default_factory=lambda: uuid.uuid4().hex)
    event_id: str
    player_id: str
    player_name: str
    team: str | None = None
    position: str | None = None
    old_status: str | None = None
    new_status: str | None = None
    summary: str
    summary_ok: bool = True
    to_email: str
    to_name: str
    detected_at: datetime
    enqueued_at: datetime = Field(default_factory=utcnow)
    attempts: int = 0
