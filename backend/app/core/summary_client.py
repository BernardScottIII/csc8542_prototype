"""Client for the summary component: POST /summary/{player_id} with the player's status and news."""

from typing import Protocol

import httpx

from app.core.contracts import InjuryContext, InjuryDetails


class SummaryError(Exception):
    pass


def summary_request(ctx: InjuryContext) -> dict:
    """Body for POST /summary/{player_id}: the status change that triggered the alert,
    the player's current status, and news (no follower data)."""
    injury = ctx.injury or InjuryDetails()
    return {
        "status_change": {"old": ctx.change.old, "new": ctx.change.new},
        "player_status": {
            "injury_status": injury.status,
            "roster_status": injury.roster_status,
            "injury_body_part": injury.body_part,
            "injury_notes": injury.notes,
            "news_updated": injury.news_updated
        },
        "articles": [article.model_dump() for article in ctx.articles],
    }


class SummaryClient(Protocol):
    def get_summary(self, ctx: InjuryContext) -> str: ...


class HttpSummaryClient:
    def __init__(self, base_url: str, timeout_s: float = 45.0, client: httpx.Client | None = None):
        self._client = client or httpx.Client(base_url=base_url, timeout=timeout_s)

    def get_summary(self, ctx: InjuryContext) -> str:
        player_id = ctx.player.id
        try:
            response = self._client.post(f"/summary/{player_id}", json=summary_request(ctx))
            response.raise_for_status()
            text = response.json()["summary"]
        except (httpx.HTTPError, KeyError, TypeError, ValueError) as exc:
            raise SummaryError(f"summary service failed for {player_id}: {exc}") from exc
        if not isinstance(text, str) or not text.strip():
            raise SummaryError(f"summary service returned no text for {player_id}")
        return text.strip()


class StubSummaryClient:
    """Stand-in until summary/ is wired up; keeps the pipeline end-to-end."""

    def get_summary(self, ctx: InjuryContext) -> str:
        return f"[stub] AI summary for Sleeper player {ctx.player.id} will appear here."


def fallback_summary(ctx: InjuryContext) -> str:
    """Used when the summary service is down so the alert still goes out."""
    parts = [f"{ctx.player.name}'s injury status changed from "
             f"{ctx.change.old or 'none'} to {ctx.change.new or 'none'}."]
    if ctx.injury and ctx.injury.body_part:
        parts.append(f"Reported injury: {ctx.injury.body_part}.")
    if ctx.injury and ctx.injury.notes:
        parts.append(ctx.injury.notes)
    parts.append("A detailed summary is temporarily unavailable.")
    return " ".join(parts)
