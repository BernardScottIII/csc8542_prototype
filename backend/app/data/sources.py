"""Where raw Sleeper player data comes from (live API or saved JSON snapshot)."""

from __future__ import annotations

import json
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any, Protocol

import httpx
from pydantic import BaseModel, ConfigDict

SLEEPER_BASE_URL = "https://api.sleeper.app/v1"

RawPlayers = dict[str, dict[str, Any]]


class PlayerSource(Protocol):
    def fetch_players(self) -> RawPlayers: ...


class FileSource:
    """Reads a saved /v1/players/nfl response (local dev; Sleeper asks for at 
    most one live pull a day)."""

    def __init__(self, path: str | Path) -> None:
        self._path = Path(path)

    def fetch_players(self) -> RawPlayers:
        return json.loads(self._path.read_text())


class NflState(BaseModel):
    """Represents the state of the NFL league as returned by the Sleeper API."""
    
    model_config = ConfigDict(frozen=True)

    season: int
    week: int


class SleeperApiSource:
    def __init__(
        self,
        client: httpx.Client,
        *,
        timeout: float = 30.0,
        max_attempts: int = 3,
        backoff_seconds: float = 1.0,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._client = client
        self._timeout = timeout
        self._max_attempts = max_attempts
        self._backoff_seconds = backoff_seconds
        self._sleep = sleep

    def fetch_players(self) -> RawPlayers:
        return self._get_json("/players/nfl")

    def fetch_state(self) -> NflState:
        return NflState.model_validate(self._get_json("/state/nfl"))

    def _get_json(self, path: str) -> Any:
        """GET with retries on 5xx and transport errors; last attempt's error propagates."""
        url = f"{SLEEPER_BASE_URL}{path}"
        for attempt in range(self._max_attempts - 1):
            try:
                response = self._client.get(url, timeout=self._timeout)
            except httpx.TransportError:
                pass
            else:
                if response.status_code < 500:
                    return response.raise_for_status().json()
            self._sleep(self._backoff_seconds * 2**attempt)
        return self._client.get(url, timeout=self._timeout).raise_for_status().json()
    