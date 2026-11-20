import json
from datetime import UTC, datetime
from pathlib import Path

import pytest
from pydantic import ValidationError

from app.data.contracts import (
    InjuryContext,
    InjuryEvent,
    NewsArticle,
    PlayerSnapshot,
    WeeklyStat,
    context_key,
    )

FIXTURE = Path(__file__).parents[1] / "fixtures" / "sample_context.json"

@pytest.fixture
def raw():
    return json.loads(FIXTURE.read_text())

def test_sample_context_validates_with_typed_fields(raw):
    ctx = InjuryContext.model_validate(raw)
    assert ctx.detected_at.tzinfo is not None
    assert ctx.injury.since.tzinfo is not None
    assert ctx.injury.news_updated.tzinfo is not None
    assert isinstance(ctx.stats[0], WeeklyStat)
    assert isinstance(ctx.articles[0], NewsArticle)

def test_context_json_round_trip(raw):
    ctx = InjuryContext.model_validate(raw)
    assert InjuryContext.model_validate_json(ctx.model_dump_json()) == ctx

def test_stats_may_be_null(raw):
    raw["stats"] = None
    assert InjuryContext.model_validate(raw).stats is None

def test_cleared_injury_has_null_status_and_since(raw):
    raw["change"].update(old="Questionable", new=None)
    raw["injury"].update(status=None, since=None, news_updated=None)
    ctx = InjuryContext.model_validate(raw)
    assert ctx.injury.status is None and ctx.injury.since is None

def test_unknown_fields_rejected(raw):
    raw["injury"]["practice_participation"] = "Limited"
    with pytest.raises(ValidationError):
        InjuryContext.model_validate(raw)

@pytest.mark.parametrize("field", ["status", "injury_notes"])
def test_only_injury_status_change_allowed(raw, field):
    raw["change"]["field"] = field
    with pytest.raises(ValidationError):
        InjuryContext.model_validate(raw)

@pytest.mark.parametrize("path", [("detected_at",), ("injury", "since"),
                                  ("articles", 0, "published_at")])
def test_datetimes_must_be_timezone_aware(raw, path):
    target = raw
    for key in path[:-1]:
        target = target[key]
    target[path[-1]] = "2026-11-06T14:05:00"
    with pytest.raises(ValidationError):
        InjuryContext.model_validate(raw)


def test_event_points_at_its_context(raw):
    ctx = InjuryContext.model_validate(raw)
    event = InjuryEvent.from_context(ctx)
    assert event.context_key == context_key(ctx.event_id) == f"context:injury:{ctx.event_id}"
    assert event.player_id == ctx.player.id
    assert event.detected_at == ctx.detected_at

def test_event_stream_fields_are_flat_strings_and_round_trip(raw):
    event = InjuryEvent.from_context(InjuryContext.model_validate(raw))
    fields = event.to_stream_fields()
    assert all(isinstance(v, str) for v in fields.values())
    assert InjuryEvent.from_stream_fields(fields) == event

def snapshot_data(**overrides):
    data = {
        "player_id": "4866",
        "name": "Saquon Barkley",
        "team": "PHI",
        "position": "RB",
        "injury_status": "Questionable",
        "roster_status": "Active",
        "injury_body_part": "Hamstring",
        "injury_notes": None,
        "news_updated": "2026-11-05T22:40:46.866Z",
        "gsis_id": "00-0034844",
        "injury_since": "2026-11-06T14:05:00Z",
    }
    return {**data, **overrides}

def test_player_snapshot_json_round_trip_keeps_injury_since():
    snap = PlayerSnapshot.model_validate(snapshot_data())
    restored = PlayerSnapshot.model_validate_json(snap.model_dump_json())
    assert restored == snap
    assert restored.injury_since == datetime(2026, 11, 6, 14, 5, tzinfo=UTC)

def test_player_snapshot_rejects_numeric_player_id():
    with pytest.raises(ValidationError):
        PlayerSnapshot.model_validate(snapshot_data(player_id=4866))


@pytest.mark.parametrize("field", ["news_updated", "injury_since"])
def test_player_snapshot_datetimes_must_be_timezone_aware(field):
    with pytest.raises(ValidationError):
        PlayerSnapshot.model_validate(snapshot_data(**{field: "2026-11-06T14:05:00"}))

def test_articles_serialize_with_the_summary_services_field_names(raw):
    ctx = InjuryContext.model_validate(raw)
    assert ctx.model_dump(mode="json")["articles"] == [{
        "title": "Barkley (hamstring) limited at practice",
        "source": "Rotowire via ESPN",
        "published_at": "2026-11-06T13:30:00Z",
        "content": "Barkley was a limited participant at Thursday's practice while managing a hamstring injury.",
    }]


def test_context_without_articles_has_an_empty_list(raw):
    del raw["articles"]
    assert InjuryContext.model_validate(raw).articles == []
