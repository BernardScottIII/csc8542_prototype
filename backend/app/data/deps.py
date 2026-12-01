"""Composition root for building concrete adapters. Tests override these dependencies."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from datetime import UTC, datetime
from functools import lru_cache

import httpx
import redis
from fastapi import Depends
from sqlalchemy.orm import Session, sessionmaker

from app.data.cache import EventPublisher, SnapshotStore
from app.data.config import Settings
from app.data.league import SleeperLeagueClient
from app.data.news import EspnNews
from app.data.pipeline import IngestionService
from app.data.repository import FollowRepository, create_session_factory
from app.data.sources import FileSource, NflState, PlayerSource, SleeperApiSource
from app.data.stats import NflverseStats


@lru_cache
def get_settings() -> Settings:
    return Settings.from_env()


@lru_cache
def _session_factory(sqlite_path: str) -> sessionmaker[Session]:
    return create_session_factory(sqlite_path)


@lru_cache
def _redis(url: str) -> redis.Redis:
    return redis.Redis.from_url(url, decode_responses=True)


@lru_cache
def _http() -> httpx.Client:
    return httpx.Client()


@lru_cache
def _stats() -> NflverseStats:
    return NflverseStats(_http())    # one instance, so its daily cache survives across runs

@lru_cache
def _news() -> EspnNews:
    return EspnNews(_http())        # one instance, so its daily ID map cache survives across runs


def player_source(settings: Settings, client: httpx.Client) -> PlayerSource:
    path = settings.source_file
    return FileSource(path) if path else SleeperApiSource(client)


def get_repo(settings: Settings = Depends(get_settings)) -> Iterator[FollowRepository]:
    with _session_factory(settings.sqlite_path)() as session:
        yield FollowRepository(session)


def get_snapshot_store(settings: Settings = Depends(get_settings)) -> SnapshotStore:
    return SnapshotStore(_redis(settings.redis_url))


def get_league_client() -> SleeperLeagueClient:
    return SleeperLeagueClient(_http())


def get_state() -> Callable[[], NflState]:
    """Season/week always come from the live /v1/state/nfl, also in file mode."""
    return SleeperApiSource(_http()).fetch_state


def build_ingestion_service(settings: Settings, repo: FollowRepository) -> IngestionService:
    client = _redis(settings.redis_url)
    return IngestionService(
        source=player_source(settings, _http()),
        state=get_state(),
        store=SnapshotStore(client),
        publisher=EventPublisher(client),
        follows=repo,
        stats=_stats(),
        news=_news(),
        clock=lambda: datetime.now(UTC),
    )


def get_ingestion_service(
    settings: Settings = Depends(get_settings), repo: FollowRepository = Depends(get_repo)
) -> IngestionService:
    return build_ingestion_service(settings, repo)


def run_ingestion_once(settings: Settings) -> None:
    """One poll with its own database session (used by the background poller)."""
    with _session_factory(settings.sqlite_path)() as session:
        build_ingestion_service(settings, FollowRepository(session)).run_once()
