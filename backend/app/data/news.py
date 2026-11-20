"""Recent player news from ESPN's fantasy API, matched to Sleeper players by espn_id."""

from __future__ import annotations

import logging
from collections.abc import Callable, Mapping
from datetime import UTC, datetime, timedelta
from typing import Any, Protocol

import httpx

from app.data.contracts import NewsArticle
from app.data.stats import ID_MAP_URL, parse_id_map

log = logging.getLogger(__name__)

ESPN_NEWS_URL = "https://site.api.espn.com/apis/fantasy/v2/games/ffl/news/players"
ESPN_PAGE_SIZE = 20     # items per request; ESPN stories are skipped
ROTOWIRE_SOURCE = "Rotowire via ESPN"


def parse_espn_news(payload: Mapping[str, Any]) -> list[NewsArticle]:
    """ESPN fantasy news JSON -> articles in ESPN's order (newest first).

    Only Rotowire items are kept: short plain-text news about this player. ESPN's own
    stories are long league-wide HTML articles, so they're skipped, as are items with no text.
    """
    return [
        NewsArticle(
            title=item["headline"].strip(),
            source=ROTOWIRE_SOURCE,
            published_at=item.get("published"),
            content=item["story"].strip(),
        )
        for item in payload.get("feed") or []
        if item.get("type") == "Rotowire"
        and (item.get("headline") or "").strip()
        and (item.get("story") or "").strip()
    ]

class NewsProvider(Protocol):
    def recent_news(self, player_id: str) -> list[NewsArticle]: ...


class NullNews:
    """Use when news is disabled."""
    def recent_news(self, player_id: str) -> list[NewsArticle]:
        return []


class EspnNews:
    """Live ESPN news per player. The sleeper_id -> espn_id map is downloaded at most once per max_age."""

    def __init__(
            self,
            client: httpx.Client,
            *,
            clock: Callable[[], datetime] = lambda: datetime.now(UTC),
            max_age: timedelta = timedelta(days=1),
            timeout: float = 10.0,
            limit: int = 5,
    ) -> None:
        self._client = client
        self._clock = clock
        self._max_age = max_age
        self._timeout = timeout
        self._limit = limit
        self._ids: dict[str, str] = {}
        self._ids_loaded_at: datetime | None = None

    def recent_news(self, player_id: str) -> list[NewsArticle]:
        """Up to `limit` newest articles; empty when the player has no ESPN ID or ESPN fails. Never raises."""
        try:
            espn_id = self._espn_ids().get(player_id)
            if espn_id is None:
                return []
            response = self._client.get(
                ESPN_NEWS_URL, params={"playerId": espn_id, "limit": ESPN_PAGE_SIZE}, timeout=self._timeout
            )
            return parse_espn_news(response.raise_for_status().json())[: self._limit]
        except Exception:
            log.exception("ESPN news unavailable for player %s", player_id)
            return []

    def _espn_ids(self) -> dict[str, str]:
        now = self._clock()
        if self._ids_loaded_at is None or now - self._ids_loaded_at >= self._max_age:
            response = self._client.get(ID_MAP_URL, timeout=self._timeout, follow_redirects=True)
            self._ids = parse_id_map(response.raise_for_status().text, column="espn_id")
            self._ids_loaded_at = now
        return self._ids
