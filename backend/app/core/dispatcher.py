"""Reads injury events from data/'s Redis stream and fans them out as email jobs."""

import logging
import threading

import redis as redis_lib

from app.core.contracts import (
    CORE_GROUP,
    INJURY_STREAM,
    NOTIFY_QUEUE,
    InjuryContext,
    NotificationJob,
)
from app.core.metrics import Metrics
from app.core.summary_client import SummaryClient, SummaryError, fallback_summary

log = logging.getLogger(__name__)


class EventDispatcher:
    def __init__(self, redis, summary: SummaryClient, metrics: Metrics,
                 consumer: str = "core-1", block_ms: int = 1000):
        self._r = redis
        self._summary = summary
        self._metrics = metrics
        self._consumer = consumer
        self._block_ms = block_ms
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    # -- stream plumbing -------------------------------------------------
    def ensure_group(self) -> None:
        try:
            # id="0": a fresh group also picks up events published before core started.
            self._r.xgroup_create(INJURY_STREAM, CORE_GROUP, id="0", mkstream=True)
        except redis_lib.ResponseError as exc:
            if "BUSYGROUP" not in str(exc):
                raise

    def poll_once(self, count: int = 10, pending: bool = False, block: bool = True) -> int:
        """Process one batch. ``pending=True`` replays entries this consumer never acked."""
        streams = {INJURY_STREAM: "0" if pending else ">"}
        resp = self._r.xreadgroup(CORE_GROUP, self._consumer, streams, count=count,
                                  block=None if pending or not block else self._block_ms)
        handled = 0
        for _stream, entries in resp or []:
            for entry_id, fields in entries:
                if fields:  # acked-but-trimmed pending entries come back empty
                    try:
                        self.handle(fields)
                    except redis_lib.ConnectionError:
                        raise  # leave unacked; replayed after reconnect
                    except Exception:
                        log.exception("dropping bad event %s", entry_id)
                        self._metrics.incr("bad_events")
                self._r.xack(INJURY_STREAM, CORE_GROUP, entry_id)
                handled += 1
        return handled

    # -- business logic --------------------------------------------------
    def handle(self, fields: dict) -> int:
        """Turn one stream entry into one job per follower. Returns jobs enqueued."""
        raw = self._r.get(fields.get("context_key", ""))
        if raw is None:
            log.warning("context missing for event %s", fields.get("event_id"))
            self._metrics.incr("context_missing")
            return 0
        ctx = InjuryContext.model_validate_json(raw)
        self._metrics.incr("events")
        if not ctx.followers:
            return 0

        # One summary per event, shared by every follower.
        try:
            summary, ok = self._summary.get_summary(ctx.player.id), True
        except SummaryError as exc:
            log.warning("%s; using fallback text", exc)
            self._metrics.incr("summary_failures")
            summary, ok = fallback_summary(ctx), False

        jobs = [
            NotificationJob(
                event_id=ctx.event_id, player_id=ctx.player.id, player_name=ctx.player.name,
                team=ctx.player.team, position=ctx.player.position,
                old_status=ctx.change.old, new_status=ctx.change.new,
                summary=summary, summary_ok=ok,
                to_email=f.email, to_name=f.display_name, detected_at=ctx.detected_at,
            ).model_dump_json()
            for f in ctx.followers
        ]
        self._r.rpush(NOTIFY_QUEUE, *jobs)
        self._metrics.incr("jobs_enqueued", len(jobs))
        return len(jobs)

    # -- lifecycle -------------------------------------------------------
    def _run(self) -> None:
        ready = False
        while not self._stop.is_set():
            try:
                if not ready:
                    self.ensure_group()
                    while self.poll_once(pending=True):
                        pass
                    ready = True
                self.poll_once()
            except redis_lib.ConnectionError as exc:
                log.warning("dispatcher: redis unavailable (%s), retrying", exc)
                ready = False
                self._stop.wait(2)
            except Exception:
                log.exception("dispatcher: unexpected error")
                self._stop.wait(1)

    def start(self) -> None:
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="core-dispatcher", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=5)

    @property
    def alive(self) -> bool:
        return bool(self._thread and self._thread.is_alive())
