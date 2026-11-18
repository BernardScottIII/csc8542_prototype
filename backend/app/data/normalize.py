"""Pure normalization: raw Sleeper /v1/players/nfl dict -> PlayerSnapshot."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import UTC, datetime, timedelta
from typing import Any

from app.data.contracts import PlayerSnapshot

FANTASY_POSITIONS = frozenset({"QB", "RB", "WR", "TE", "K", "DEF"})
_EPOCH = datetime(1970, 1, 1, tzinfo=UTC)


def normalize_players(raw: Mapping[str, Mapping[str, Any]]) -> dict[str, PlayerSnapshot]:
    """Keep fantasy-eligible players who are on an NFL team, keyed by Sleeper player ID."""
    return {
        player_id: _to_snapshot(player_id, player)
        for player_id, player in raw.items()
        if _is_tracked(player)
    }


def _is_tracked(player: Mapping[str, Any]) -> bool:
    on_team = player.get("team") is not None
    fantasy_eligible = not FANTASY_POSITIONS.isdisjoint(player.get("fantasy_positions") or ())
    return on_team and fantasy_eligible


def _to_snapshot(player_id: str, player: Mapping[str, Any]) -> PlayerSnapshot:
    return PlayerSnapshot(
        player_id=player_id,
        name=player.get("full_name") or f"{player['first_name']} {player['last_name']}",
        team=player["team"],
        position=player["position"],
        injury_status=player.get("injury_status"),
        roster_status=player.get("status"),
        injury_body_part=player.get("injury_body_part"),
        injury_notes=player.get("injury_notes"),
        news_updated=_from_epoch_ms(player.get("news_updated")),
        gsis_id=(player.get("gsis_id") or "").strip() or None,
    )


def _from_epoch_ms(value: int | None) -> datetime | None:
    return None if value is None else _EPOCH + timedelta(milliseconds=value)
