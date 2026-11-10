"""Redis adapters: stored player snapshot and injury event publisher.

The injected redis.Redis must use decode_responses=True.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime

import redis
from pydantic import AwareDatetime, BaseModel

from app.data.contracts import CONTEXT_TTL_SECONDS, INJURY_STREAM, InjuryContext, InjuryEvent, PlayerSnapshot

SNAPSHOT_KEY = "snapshot:players"        # hash: player_id -> PlayerSnapshot JSON
SNAPSHOT_META_KEY = "snapshot:meta"      # hash: updated_at, season, week, players


class SnapshotMeta(BaseModel):
    updated_at: AwareDatetime
    season: int
    week: int
    players: int


class SnapshotStore:
    def __init__(self, client: redis.Redis) -> None:
        self._redis = client

    def load(self) -> dict[str, PlayerSnapshot]:
        """The last saved snapshot; empty before the first (baseline) run."""
        return {
            player_id: PlayerSnapshot.model_validate_json(value)
            for player_id, value in self._redis.hgetall(SNAPSHOT_KEY).items()
        }

    def save(
        self, snapshot: Mapping[str, PlayerSnapshot], *, updated_at: datetime, season: int, week: int
    ) -> None:
        """Replace the stored snapshot and its meta in one transaction."""
        meta = SnapshotMeta(updated_at=updated_at, season=season, week=week, players=len(snapshot))
        pipe = self._redis.pipeline(transaction=True)
        pipe.delete(SNAPSHOT_KEY)
        if snapshot:
            pipe.hset(SNAPSHOT_KEY, mapping={pid: p.model_dump_json() for pid, p in snapshot.items()})
        pipe.hset(SNAPSHOT_META_KEY, mapping={k: str(v) for k, v in meta.model_dump(mode="json").items()})
        pipe.execute()

    def meta(self) -> SnapshotMeta | None:
        raw = self._redis.hgetall(SNAPSHOT_META_KEY)
        return SnapshotMeta.model_validate(raw) if raw else None


class EventPublisher:
    def __init__(self, client: redis.Redis, *, ttl_seconds: int = CONTEXT_TTL_SECONDS) -> None:
        self._redis = client
        self._ttl_seconds = ttl_seconds

    def publish(self, context: InjuryContext) -> InjuryEvent:
        """Write the context first, then announce it, so consumers never see a dangling key."""
        event = InjuryEvent.from_context(context)
        self._redis.set(event.context_key, context.model_dump_json(), ex=self._ttl_seconds)
        self._redis.xadd(INJURY_STREAM, event.to_stream_fields())
        return event