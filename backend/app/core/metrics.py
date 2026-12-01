"""Latency / throughput / failure bookkeeping in Redis, for the load tests.

Latency = time the email was handed to the SMTP server minus the time data/
detected the injury change (the proposal's "95% within two minutes").
"""

import json
import math
from datetime import datetime

from app.core.contracts import NOTIFY_DEAD, NOTIFY_QUEUE, NotificationJob, utcnow

COUNTERS = "notify:counters"
DELIVERIES = "notify:deliveries"
SCALING = "notify:scaling"
FAILURES = "notify:failures"
_KEEP = 100_000


def _percentile(sorted_values: list[float], pct: float) -> float | None:
    if not sorted_values:
        return None
    idx = max(0, math.ceil(pct / 100 * len(sorted_values)) - 1)
    return round(sorted_values[idx], 3)


class Metrics:
    def __init__(self, redis, sla_seconds: float = 120.0):
        self._r = redis
        self._sla = sla_seconds

    def incr(self, field: str, amount: int = 1) -> None:
        self._r.hincrby(COUNTERS, field, amount)

    def record_sent(self, job: NotificationJob, sent_at: datetime | None = None) -> None:
        sent_at = sent_at or utcnow()
        row = {
            "job_id": job.job_id,
            "event_id": job.event_id,
            "detected_at": job.detected_at.isoformat(),
            "enqueued_at": job.enqueued_at.isoformat(),
            "sent_at": sent_at.isoformat(),
            "latency_s": (sent_at - job.detected_at).total_seconds(),
            "queue_wait_s": (sent_at - job.enqueued_at).total_seconds(),
            "attempts": job.attempts + 1,
        }
        pipe = self._r.pipeline()
        pipe.rpush(DELIVERIES, json.dumps(row))
        pipe.ltrim(DELIVERIES, -_KEEP, -1)
        pipe.hincrby(COUNTERS, "sent", 1)
        pipe.execute()

    def record_failure(self, job: NotificationJob, error: str, final: bool) -> None:
        pipe = self._r.pipeline()
        pipe.hincrby(COUNTERS, "failed" if final else "retried", 1)
        pipe.rpush(FAILURES, json.dumps({
            "job_id": job.job_id, "attempt": job.attempts, "final": final,
            "error": error[:300], "at": utcnow().isoformat(),
        }))
        pipe.ltrim(FAILURES, -1000, -1)
        pipe.execute()

    def record_scale(self, workers: int, queue_depth: int, reason: str) -> None:
        self._r.rpush(SCALING, json.dumps({
            "at": utcnow().isoformat(), "workers": workers,
            "queue_depth": queue_depth, "reason": reason,
        }))
        self._r.ltrim(SCALING, -1000, -1)

    def snapshot(self) -> dict:
        counters = {k: int(v) for k, v in self._r.hgetall(COUNTERS).items()}
        rows = [json.loads(r) for r in self._r.lrange(DELIVERIES, 0, -1)]
        latencies = sorted(r["latency_s"] for r in rows)
        within = sum(1 for v in latencies if v <= self._sla)
        sent = counters.get("sent", 0)
        failed = counters.get("failed", 0)
        throughput = None
        if len(rows) >= 2:
            first = min(r["sent_at"] for r in rows)
            last = max(r["sent_at"] for r in rows)
            span = (datetime.fromisoformat(last) - datetime.fromisoformat(first)).total_seconds()
            throughput = round(len(rows) / span, 3) if span > 0 else None
        return {
            "counters": counters,
            "queue_depth": self._r.llen(NOTIFY_QUEUE),
            "dead_letters": self._r.llen(NOTIFY_DEAD),
            "latency_s": {
                "count": len(latencies),
                "p50": _percentile(latencies, 50),
                "p95": _percentile(latencies, 95),
                "max": round(latencies[-1], 3) if latencies else None,
            },
            "sla_seconds": self._sla,
            "pct_within_sla": round(100 * within / len(latencies), 2) if latencies else None,
            "failure_rate": round(failed / (sent + failed), 4) if sent + failed else None,
            "throughput_per_s": throughput,
            "scaling_events": [json.loads(r) for r in self._r.lrange(SCALING, -50, -1)],
        }

    def reset(self) -> None:
        self._r.delete(COUNTERS, DELIVERIES, SCALING, FAILURES, NOTIFY_DEAD)
