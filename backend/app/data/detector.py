"""Pure injury-change detection over normalized player snapshots."""

from __future__ import annotations

from collections.abc import Collection, Mapping
from dataclasses import dataclass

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