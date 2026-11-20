"""Client for the summary component: GET /summary/{player_id} -> {report_count, summary}."""

from typing import Protocol

import httpx

from app.core.contracts import InjuryContext


class SummaryError(Exception):
    pass


class SummaryClient(Protocol):
    def get_summary(self, player_id: str) -> str: ...


class HttpSummaryClient:
    def __init__(self, base_url: str, timeout_s: float = 45.0):
        self._client = httpx.Client(base_url=base_url, timeout=timeout_s)

    def get_summary(self, player_id: str) -> str:
        try:
            response = self._client.get(f"/summary/{player_id}")
            response.raise_for_status()
            text = response.json()["summary"]
        except (httpx.HTTPError, KeyError, TypeError, ValueError) as exc:
            raise SummaryError(f"summary service failed for {player_id}: {exc}") from exc
        if not isinstance(text, str) or not text.strip():
            raise SummaryError(f"summary service returned no text for {player_id}")
        return text.strip()


class StubSummaryClient:
    """Stand-in until summary/ is wired up; keeps the pipeline end-to-end."""

    def get_summary(self, player_id: str) -> str:
        return f"[stub] AI summary for Sleeper player {player_id} will appear here."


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
