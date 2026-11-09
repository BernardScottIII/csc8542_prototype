"""Pure injury-change detection over normalized player snapshots."""

from __future__ import annotations

from collections.abc import Collection, Mapping
from dataclasses import dataclass
from datetime import datetime

from app.data.contracts import PlayerSnapshot

Snapshot = Mapping[str, PlayerSnapshot]


@dataclass(frozen=True)
class InjuryChange:
    player_id: str
    old: str | None
    new: str | None


def diff(prev: Snapshot, new: Snapshot, followed_ids: Collection[str]) -> list[InjuryChange]:
    """injury_status changes for followed players present in both snapshots.

    An empty prev (the baseline run) therefore emits nothing.
    """
    return [
        InjuryChange(player_id, prev[player_id].injury_status, player.injury_status)
        for player_id, player in new.items()
        if player_id in followed_ids
        and player_id in prev
        and prev[player_id].injury_status != player.injury_status
    ]


def next_snapshot(prev: Snapshot, new: Snapshot, now: datetime) -> dict[str, PlayerSnapshot]:
    """The snapshot to store after this run: new players plus injury_since."""
    return {
        player_id: _with_since(player, _injury_since(prev.get(player_id), player, now))
        for player_id, player in new.items()
    }


def _injury_since(old: PlayerSnapshot | None, player: PlayerSnapshot, now: datetime) -> datetime | None:
    if player.injury_status is None:
        return None
    if old is not None and old.injury_status == player.injury_status:
        return old.injury_since
    return now


def _with_since(player: PlayerSnapshot, since: datetime | None) -> PlayerSnapshot:
    # Re-validate instead of model_copy(update=...) so a naive 'now' is rejected.
    return PlayerSnapshot.model_validate({**player.model_dump(), "injury_since": since})