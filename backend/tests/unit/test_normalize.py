import json
from datetime import UTC, datetime
from pathlib import Path

import pytest

from app.data.contracts import PlayerSnapshot
from app.data.normalize import normalize_players

FIXTURE = Path(__file__).parents[1] / "fixtures" / "players_slice.json"


@pytest.fixture(scope="module")
def players():
    return normalize_players(json.loads(FIXTURE.read_text()))


@pytest.mark.parametrize(
    "player_id, kept",
    [
        ("4881", True),    # rostered IR: injury_status IR, status Inactive
        ("11895", True),   # PUP: injury_status PUP, status Active
        ("4866", True),    # Questionable
        ("13705", True),   # healthy, news_updated null
        ("PHI", True),     # team defense
        ("12530", True),   # position DB, but fantasy_positions includes WR
        ("5892", True),    # Out, gsis_id has a leading space
        ("3321", False),   # team null with a stale Questionable tag
        ("289", False),    # team null, status "Injured Reserve"
        ("7640", False),   # LB (DL/LB only): not a fantasy position
    ],

)
def test_keeps_only_on_team_fantasy_players(players, player_id, kept):
    assert (player_id in players) is kept


def test_required_fields_kept(players):
    assert players["4881"] == PlayerSnapshot(
        player_id="4881",
        name="Lamar Jackson",
        team="BAL",
        position="QB",
        injury_status="IR",
        roster_status="Inactive",
        injury_body_part="Thumb",
        injury_notes="Surgery",
        news_updated=datetime(2026, 11, 5, 21, 50, 46, 176000, tzinfo=UTC),
        gsis_id="00-0034796",
    )


def test_news_updated_epoch_ms_becomes_utc_datetime(players):
    assert players["4866"].news_updated == datetime(2026, 11, 5, 22, 40, 46, 866000, tzinfo=UTC)
    assert players["13705"].news_updated is None


def test_missing_fields_become_none(players):
    # Sleeper's DEF entries have no full_name, status, injury_*, news_updated or gsis_id keys.
    defense = players["PHI"]
    assert defense.name == "Philadelphia Eagles"
    assert defense.position == "DEF"
    assert defense.injury_status is None
    assert defense.roster_status is None
    assert defense.injury_body_part is None
    assert defense.injury_notes is None
    assert defense.news_updated is None
    assert defense.gsis_id is None


def test_gsis_id_whitespace_is_stripped(players):
    assert players["5892"].gsis_id == "00-0035685"
