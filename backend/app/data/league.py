"""Import a user's follows from their Sleeper leagues (on demand via username)."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any, Protocol

import httpx

from app.data.repository import SyncResult
from app.data.sources import SLEEPER_BASE_URL


class SleeperUserNotFound(LookupError):
    pass


def players_owned_by(rosters: Iterable[Mapping[str, Any]], user_id: str) -> set[str]:
    """Players on every roster the user owns or co-owns.

    Sleeper's `players` already includes the IR (`reserve`) and `taxi` players.
    """
    return {
        player_id
        for roster in rosters
        if roster.get("owner_id") == user_id or user_id in (roster.get("co_owners") or ())
        for player_id in roster.get("players") or ()
    }


@dataclass(frozen=True)
class OwnedPlayers:
    user_id: str
    league_ids: list[str]
    player_ids: set[str]


class SleeperLeagueClient:
    """No retries: imports are user-triggered, so a failure is reported and can be retried."""

    def __init__(self, client: httpx.Client, *, timeout: float = 10.0) -> None:
        self._client = client
        self._timeout = timeout

    def owned_players(self, username: str, season: int) -> OwnedPlayers:
        user = self._get_json(f"/user/{username}")
        if user is None:
            raise SleeperUserNotFound(username)
        user_id = user["user_id"]
        leagues = self._get_json(f"/user/{user_id}/leagues/nfl/{season}") or []
        league_ids = [league["league_id"] for league in leagues]
        rosters = [
            roster for league_id in league_ids
            for roster in self._get_json(f"/league/{league_id}/rosters") or []
        ]
        return OwnedPlayers(user_id, league_ids, players_owned_by(rosters, user_id))

    def _get_json(self, path: str) -> Any:
        response = self._client.get(f"{SLEEPER_BASE_URL}{path}", timeout=self._timeout)
        return response.raise_for_status().json()


class SleeperFollowStore(Protocol):
    def set_sleeper_account(self, user_id: int, username: str, sleeper_user_id: str) -> None: ...
    def sync_sleeper_follows(self, user_id: int, player_ids: set[str]) -> SyncResult: ...


@dataclass(frozen=True)
class ImportResult:
    leagues: int
    players_imported: int    # follows added by this import
    players_removed: int     # imported follows no longer on any roster


def import_sleeper_follows(
    repo: SleeperFollowStore,
    client: SleeperLeagueClient,
    user_id: int,
    username: str,
    season: int,
) -> ImportResult:
    owned = client.owned_players(username, season)
    repo.set_sleeper_account(user_id, username, owned.user_id)
    sync = repo.sync_sleeper_follows(user_id, owned.player_ids)
    return ImportResult(len(owned.league_ids), sync.added, sync.removed)