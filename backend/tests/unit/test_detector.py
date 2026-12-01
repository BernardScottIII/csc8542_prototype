import json
from datetime import UTC, datetime
from pathlib import Path

import pytest
from pydantic import ValidationError

from app.data.detector import InjuryChange, diff, next_snapshot
from app.data.normalize import normalize_players

FIXTURES = Path(__file__).parents[1] / "fixtures"
T0 = datetime(2026, 11, 5, 23, 0, tzinfo=UTC)   # baseline run
T1 = datetime(2026, 11, 6, 23, 0, tzinfo=UTC)   # next run


def load(name):
    return normalize_players(json.loads((FIXTURES / name).read_text()))


@pytest.fixture(scope="module")
def before():
    return load("players_before.json")


@pytest.fixture(scope="module")
def after():
    return load("players_after.json")


@pytest.fixture(scope="module")
def changes(before, after):
    return diff(before, after, followed_ids=set(after))


@pytest.mark.parametrize(
    "change",
    [
        InjuryChange("9509", None, "Questionable"),
        InjuryChange("4866", "Questionable", "Out"),
        InjuryChange("5892", "Out", "IR"),
        InjuryChange("4881", "IR", None),
        InjuryChange("4943", "Out", None),
    ],
    ids=["none-to-questionable", "questionable-to-out", "out-to-ir", "ir-activated", "out-cleared"],
)
def test_injury_status_change_emits(changes, change):
    assert change in changes


@pytest.mark.parametrize(
    "player_id",
    ["2216", "12534", "8110", "7564"],
    ids=["status-only", "notes-only", "body-part-only", "news-updated-only"],
)
def test_other_field_changes_do_not_emit(changes, player_id):
    assert player_id not in {c.player_id for c in changes}


def test_unfollowed_player_does_not_emit(before, after):
    changes = diff(before, after, followed_ids=set(after) - {"4866"})
    assert {c.player_id for c in changes} == {"9509", "5892", "4881", "4943"}


def test_baseline_run_emits_nothing(after):
    assert diff({}, after, followed_ids=set(after)) == []


def test_player_in_only_one_snapshot_does_not_emit(before, after):
    # 9509 first appears in the new snapshot (e.g. signed); 4881 drops out of it (e.g. released).
    prev = {pid: p for pid, p in before.items() if pid != "9509"}
    new = {pid: p for pid, p in after.items() if pid != "4881"}
    changes = diff(prev, new, followed_ids=set(before))
    assert {c.player_id for c in changes} == {"5892", "4866", "4943"}


@pytest.fixture(scope="module")
def baseline(before):
    return next_snapshot({}, before, T0)


def test_baseline_sets_injury_since_for_injured_players_only(baseline):
    assert {pid: p.injury_since for pid, p in baseline.items()} == {
        "4866": T0, "5892": T0, "4881": T0, "4943": T0,
        "2216": T0, "12534": T0, "8110": T0,
        "9509": None, "7564": None,
    }


@pytest.mark.parametrize(
    "player_id, expected",
    [
        ("4866", T1),
        ("5892", T1),
        ("9509", T1),
        ("2216", T0),
        ("12534", T0),
        ("8110", T0),
        ("4881", None),
        ("4943", None),
        ("7564", None),
    ],
    ids=[
        "questionable-to-out-resets",
        "out-to-ir-resets",
        "newly-questionable-starts",
        "status-only-carries",
        "notes-only-carries",
        "body-part-only-carries",
        "ir-activated-clears",
        "out-cleared-clears",
        "healthy-stays-none",
    ],
)
def test_injury_since_on_next_run(baseline, after, player_id, expected):
    assert next_snapshot(baseline, after, T1)[player_id].injury_since == expected


def test_next_snapshot_is_new_players_plus_injury_since(baseline, after):
    new = {pid: p for pid, p in after.items() if pid != "4881"}
    result = next_snapshot(baseline, new, T1)
    assert result.keys() == new.keys()
    for pid, player in result.items():
        assert player.model_copy(update={"injury_since": None}) == new[pid]


def test_next_snapshot_rejects_naive_now(before):
    with pytest.raises(ValidationError):
        next_snapshot({}, before, datetime(2026, 11, 5, 23, 0))
