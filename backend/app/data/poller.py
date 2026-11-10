"""Background polling loop, started from the FastAPI lifespan in app/main.py."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable
from datetime import datetime

from app.data.cache import SnapshotMeta

log = logging.getLogger(__name__)


async def poll_forever(
    run_once: Callable[[], object],
    interval_seconds: float,
    *,
    initial_delay: float = 0.0,
    sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
) -> None:
    """Run run_once (blocking, so in a worker thread) every interval; errors are logged, not fatal."""
    await sleep(initial_delay)
    while True:
        try:
            await asyncio.to_thread(run_once)
        except Exception:
            log.exception("poll failed; retrying at the next interval")
        await sleep(interval_seconds)


def initial_delay(meta: SnapshotMeta | None, interval_seconds: float, now: datetime) -> float:
    """Seconds until the next poll is due, so restarts (e.g. uvicorn --reload) don't re-fetch early."""
    if meta is None:
        return 0.0
    age = (now - meta.updated_at).total_seconds()
    return max(0.0, interval_seconds - age)
