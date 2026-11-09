import json
from pathlib import Path

import pytest

from app.data.detector import InjuryChange, diff
from app.data.normalize import normalize_players

FIXTURES = Path(__file__).parents[1] / "fixtures"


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
