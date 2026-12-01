"""Entire pipeline: fetch, normalize, diff, enrich (stats and news), publish, and save snapshot."""

from __future__ import annotations

import logging
import uuid
from collections.abc import Callable, Mapping
from datetime import datetime
from typing import Protocol

from pydantic import BaseModel, ConfigDict

from app.data.contracts import (
    Change,
    Follower,
    InjuryContext,
    InjuryDetails,
    InjuryEvent,
    NewsArticle,
    PlayerRef,
    PlayerSnapshot,
    WeeklyStat,
)
from app.data.detector import InjuryChange, diff, next_snapshot
from app.data.news import NewsProvider
from app.data.normalize import normalize_players
from app.data.sources import NflState, PlayerSource
from app.data.stats import StatsProvider

log = logging.getLogger(__name__)


class SnapshotStorage(Protocol):
    def load(self) -> dict[str, PlayerSnapshot]: ...
    def save(
        self, snapshot: Mapping[str, PlayerSnapshot], *, updated_at: datetime, season: int, week: int
    ) -> None: ...


class Publisher(Protocol):
    def publish(self, context: InjuryContext) -> InjuryEvent: ...


class FollowLookup(Protocol):
    def followed_player_ids(self) -> set[str]: ...
    def followers_of(self, player_id: str) -> list[Follower]: ...


class RunResult(BaseModel):
    model_config = ConfigDict(frozen=True)

    baseline: bool
    players: int
    events: list[InjuryEvent]


class IngestionService:
    def __init__(
        self,
        *,
        source: PlayerSource,
        state: Callable[[], NflState],
        store: SnapshotStorage,
        publisher: Publisher,
        follows: FollowLookup,
        stats: StatsProvider,
        news: NewsProvider,
        clock: Callable[[], datetime],
        new_id: Callable[[], str] = lambda: str(uuid.uuid4()),
    ) -> None:
        self._source = source
        self._state = state
        self._store = store
        self._publisher = publisher
        self._follows = follows
        self._stats = stats
        self._news = news
        self._clock = clock
        self._new_id = new_id

    def run_once(self) -> RunResult:
        now = self._clock()
        new = normalize_players(self._source.fetch_players())
        prev = self._store.load()
        state = self._state()
        snapshot = next_snapshot(prev, new, now)

        events = [
            self._publisher.publish(self._context(change, snapshot[change.player_id], state, now))
            for change in diff(prev, new, self._follows.followed_player_ids())
        ]
        # Saved last: if publishing fails, the next run sees the same changes again.
        self._store.save(snapshot, updated_at=now, season=state.season, week=state.week)
        return RunResult(baseline=not prev, players=len(snapshot), events=events)

    def _context(
        self, change: InjuryChange, player: PlayerSnapshot, state: NflState, now: datetime
    ) -> InjuryContext:
        return InjuryContext(
            event_id=self._new_id(),
            detected_at=now,
            season=state.season,
            week=state.week,
            player=PlayerRef(id=player.player_id, name=player.name, team=player.team, position=player.position),
            change=Change(field="injury_status", old=change.old, new=change.new),
            injury=InjuryDetails(
                status=player.injury_status,
                roster_status=player.roster_status,
                body_part=player.injury_body_part,
                notes=player.injury_notes,
                since=player.injury_since,
                news_updated=player.news_updated,
            ),
            stats=self._recent_stats(player, state),
            articles=self._recent_news(player),
            followers=self._follows.followers_of(player.player_id),
        )

    def _recent_stats(self, player: PlayerSnapshot, state: NflState) -> list[WeeklyStat] | None:
        try:
            return self._stats.recent_stats(player, state.season, state.week)
        except Exception:
            log.exception("stats failed for player %s; publishing with stats: null", player.player_id)
            return None

    def _recent_news(self, player: PlayerSnapshot) -> list[NewsArticle]:
        try:
            return self._news.recent_news(player.player_id)
        except Exception:
            log.exception("news failed for player %s; publishing with no articles", player.player_id)
            return []