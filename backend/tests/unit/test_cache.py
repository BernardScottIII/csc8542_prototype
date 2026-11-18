import json
from datetime import UTC, datetime
from unittest.mock import Mock

import fakeredis
import pytest

from app.data.cache import EventPublisher, SnapshotMeta, SnapshotStore
from app.data.contracts import CONTEXT_TTL_SECONDS, INJURY_STREAM, InjuryContext, InjuryEvent
from app.data.detector import next_snapshot
from app.data.normalize import normalize_players
from tests.fakes import FIXTURES

T0 = datetime(2026, 11, 5, 23, 0, tzinfo=UTC)


@pytest.fixture
def redis():
    return fakeredis.FakeRedis(decode_responses=True)


@pytest.fixture
def snapshot():
    raw = json.loads((FIXTURES / "players_before.json").read_text())
    return next_snapshot({}, normalize_players(raw), T0)


@pytest.fixture
def context():
    return InjuryContext.model_validate_json((FIXTURES / "sample_context.json").read_text())


def test_empty_store_means_baseline(redis):
    store = SnapshotStore(redis)
    assert store.load() == {}
    assert store.meta() is None


def test_snapshot_round_trip_keeps_injury_since(redis, snapshot):
    store = SnapshotStore(redis)
    store.save(snapshot, updated_at=T0, season=2026, week=9)
    loaded = store.load()
    assert loaded == snapshot
    assert loaded["4866"].injury_since == T0


def test_save_replaces_the_previous_snapshot(redis, snapshot):
    store = SnapshotStore(redis)
    store.save(snapshot, updated_at=T0, season=2026, week=9)
    smaller = {pid: p for pid, p in snapshot.items() if pid != "4881"}
    store.save(smaller, updated_at=T0, season=2026, week=9)
    assert store.load().keys() == smaller.keys()


def test_meta_records_the_last_save(redis, snapshot):
    store = SnapshotStore(redis)
    store.save(snapshot, updated_at=T0, season=2026, week=9)
    assert store.meta() == SnapshotMeta(updated_at=T0, season=2026, week=9, players=9)


def test_publish_writes_context_with_ttl(redis, context):
    event = EventPublisher(redis).publish(context)
    assert InjuryContext.model_validate_json(redis.get(event.context_key)) == context
    assert 0 < redis.ttl(event.context_key) <= CONTEXT_TTL_SECONDS


def test_publish_adds_a_stream_entry_that_validates(redis, context):
    event = EventPublisher(redis).publish(context)
    ((_entry_id, fields),) = redis.xrange(INJURY_STREAM)
    assert InjuryEvent.from_stream_fields(fields) == event == InjuryEvent.from_context(context)


def test_publish_writes_context_before_announcing_it(redis, context):
    spy = Mock(wraps=redis)
    EventPublisher(spy).publish(context)
    calls = [name for name, _args, _kwargs in spy.method_calls]
    assert calls.index("set") < calls.index("xadd")