"""Output contract of the data component."""

from __future__ import annotations

from typing import Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict

INJURY_STREAM = "events:injury"
CONTEXT_KEY_PREFIX = "context:injury:"
CONTEXT_TTL_SECONDS = 24 * 60 * 60

def context_key(event_id: str) -> str:
    return f"{CONTEXT_KEY_PREFIX}{event_id}"

class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

class PlayerRef(_Model):
    id: str
    name: str
    team: str | None
    position: str

class Change(_Model):
    field: Literal["injury_status"]
    old: str | None
    new: str | None

class InjuryDetails(_Model):
    status: str | None                  # Sleeper injury_status (None = cleared)
    roster_status: str | None           # Sleeper status, e.g. "Active", "Inactive"
    body_part: str | None
    notes: str | None
    since: AwareDatetime | None         # first time we saw current status
    news_updated: AwareDatetime | None  # Sleeper news_updated (ms) converted to UTC


class WeeklyStat(_Model):
    season: int
    week: int
    fantasy_points_ppr: float | None = None
    targets: int | None = None
    receptions: int | None = None
    receiving_yards: float | None = None
    receiving_tds: int | None = None
    rushing_yards: float | None = None
    rushing_tds: int | None = None
    passing_yards: float | None = None
    passing_tds: int | None = None


class NewsArticle(_Model):
    """One news item, with the field names the summary service accepts."""
    title: str
    source: str
    published_at: AwareDatetime | None
    content: str


class Follower(_Model):
    user_id: int
    email: str
    display_name: str


class InjuryContext(_Model):
    event_id: str
    detected_at: AwareDatetime
    season: int
    week: int
    player: PlayerRef
    change: Change
    injury: InjuryDetails
    stats: list[WeeklyStat] | None
    articles: list[NewsArticle] = []    # newest first; empty when there's no news
    # TODO: Consider making followers optional (None) if needed.
    followers: list[Follower]       # should we allow this to be None?


class InjuryEvent(_Model):
    event_id: str
    player_id: str
    context_key: str
    detected_at: AwareDatetime

    @classmethod
    def from_context(cls, ctx: InjuryContext) -> InjuryEvent:
        return cls(
            event_id=ctx.event_id,
            player_id=ctx.player.id,
            context_key=context_key(ctx.event_id),
            detected_at=ctx.detected_at,
        )

    def to_stream_fields(self) -> dict[str, str]:
        """Flat string fields for Redis XADD"""
        return {k: str(v) for k, v in self.model_dump(mode="json").items()}

    @classmethod
    def from_stream_fields(cls, fields: dict[str, str]) -> InjuryEvent:
        """Expects string values: read Redis with decode_responses=True."""
        return cls.model_validate(fields)

class PlayerSnapshot(_Model):
    """One tracked player in our stored snapshot (internal state)"""
    player_id: str
    name: str
    team: str                                   # players with no team are filtered out
    position: str
    injury_status: str | None                   # detection keys on this field only
    roster_status: str | None
    injury_body_part: str | None
    injury_notes: str | None
    news_updated: AwareDatetime | None
    gsis_id: str | None                         # nflverse join key for stats
    injury_since: AwareDatetime | None = None   # set by detector.next_snapshot
