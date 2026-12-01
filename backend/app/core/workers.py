"""Email worker threads plus a queue-depth autoscaler (fixed vs elastic runs)."""

import logging
import math
import threading
import time

import redis as redis_lib

from app.core.contracts import NOTIFY_DEAD, NOTIFY_QUEUE, NotificationJob
from app.core.mailer import Mailer
from app.core.metrics import Metrics

log = logging.getLogger(__name__)


class Tuning:
    """Knobs shared by all workers that can change at runtime (POST /core/workers)."""

    def __init__(self, send_delay_ms: int = 0):
        self.send_delay_ms = send_delay_ms


class EmailWorker:
    def __init__(self, name: str, redis, mailer: Mailer, metrics: Metrics,
                 max_attempts: int = 3, tuning: Tuning | None = None, poll_timeout_s: int = 1):
        self.name = name
        self._r = redis
        self._mailer = mailer
        self._metrics = metrics
        self._max_attempts = max_attempts
        self._tuning = tuning or Tuning()
        self._poll_timeout = poll_timeout_s
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def process_one(self) -> bool:
        """Pop and send one job. Returns False when the queue was empty."""
        item = self._r.blpop(NOTIFY_QUEUE, timeout=self._poll_timeout)
        if item is None:
            return False
        job = NotificationJob.model_validate_json(item[1])
        try:
            if self._tuning.send_delay_ms:
                time.sleep(self._tuning.send_delay_ms / 1000)
            self._mailer.send(job)
        except Exception as exc:
            job = job.model_copy(update={"attempts": job.attempts + 1})
            final = job.attempts >= self._max_attempts
            self._metrics.record_failure(job, repr(exc), final=final)
            self._r.rpush(NOTIFY_DEAD if final else NOTIFY_QUEUE, job.model_dump_json())
            log.warning("%s: send failed for %s (attempt %d): %s",
                        self.name, job.to_email, job.attempts, exc)
        else:
            self._metrics.record_sent(job)
        return True

    def _run(self) -> None:
        while not self._stop.is_set():
            try:
                self.process_one()
            except redis_lib.ConnectionError as exc:
                log.warning("%s: redis unavailable (%s)", self.name, exc)
                self._stop.wait(2)
            except Exception:
                log.exception("%s: unexpected error", self.name)
                self._stop.wait(1)

    def start(self) -> None:
        self._thread = threading.Thread(target=self._run, name=self.name, daemon=True)
        self._thread.start()

    def signal_stop(self) -> None:
        self._stop.set()  # finishes the current email, exits within poll_timeout

    def join(self, timeout: float | None = None) -> None:
        if self._thread:
            self._thread.join(timeout)


class WorkerPool:
    """Keeps between min and max workers. With autoscale on, sizes to queue depth:
    scale up at once to ceil(depth / jobs_per_worker); scale down one step per tick."""

    def __init__(self, redis, worker_factory, metrics: Metrics, *, min_workers: int,
                 max_workers: int, autoscale: bool, jobs_per_worker: int,
                 interval_s: float = 1.0):
        self._r = redis
        self._factory = worker_factory
        self._metrics = metrics
        self.min_workers = min_workers
        self.max_workers = max_workers
        self.autoscale = autoscale
        self.jobs_per_worker = max(1, jobs_per_worker)
        self._interval = interval_s
        self._workers: list[EmailWorker] = []
        self._seq = 0
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    @property
    def size(self) -> int:
        return len(self._workers)

    def scale_to(self, n: int, reason: str = "manual", depth: int | None = None) -> int:
        n = max(self.min_workers, min(self.max_workers, n))
        with self._lock:
            if n == len(self._workers):
                return n
            while len(self._workers) < n:
                self._seq += 1
                w = self._factory(f"core-worker-{self._seq}")
                w.start()
                self._workers.append(w)
            while len(self._workers) > n:
                self._workers.pop().signal_stop()
        try:
            if depth is None:
                depth = self._r.llen(NOTIFY_QUEUE)
            self._metrics.record_scale(n, depth, reason)
        except redis_lib.ConnectionError:
            depth = -1
        log.info("worker pool -> %d (%s, depth=%d)", n, reason, depth)
        return n

    def desired(self, depth: int) -> int:
        target = math.ceil(depth / self.jobs_per_worker)
        if target < self.size:  # scale down gently
            target = self.size - 1
        return max(self.min_workers, min(self.max_workers, target))

    def set_fixed(self, n: int) -> int:
        self.autoscale = False
        self.min_workers = self.max_workers = max(1, n)
        return self.scale_to(n, reason="fixed")

    def set_autoscale(self, min_workers: int, max_workers: int) -> None:
        self.min_workers, self.max_workers = min_workers, max_workers
        self.autoscale = True

    def _run(self) -> None:
        while not self._stop.wait(self._interval):
            if not self.autoscale:
                continue
            try:
                depth = self._r.llen(NOTIFY_QUEUE)
                target = self.desired(depth)
                if target != self.size:
                    self.scale_to(target, reason="autoscale", depth=depth)
            except redis_lib.ConnectionError:
                pass
            except Exception:
                log.exception("autoscaler error")

    def start(self) -> None:
        self._stop.clear()
        self.scale_to(self.min_workers, reason="start", depth=0)
        self._thread = threading.Thread(target=self._run, name="core-autoscaler", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        with self._lock:
            workers, self._workers = self._workers, []
        for w in workers:
            w.signal_stop()
        for w in workers:
            w.join(timeout=5)
