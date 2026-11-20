"""Recent player news from ESPN's fantasy API, matched to Sleeper players by espn_id."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from app.data.contracts import NewsArticle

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
