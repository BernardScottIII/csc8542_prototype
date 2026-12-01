"""Composition root for core: builds and owns the dispatcher and worker pool."""

import logging
import socket
from functools import lru_cache

import redis as redis_lib

from app.core.config import CoreSettings
from app.core.dispatcher import EventDispatcher
from app.core.mailer import SmtpMailer
from app.core.metrics import Metrics
from app.core.summary_client import HttpSummaryClient, StubSummaryClient
from app.core.workers import EmailWorker, Tuning, WorkerPool

log = logging.getLogger(__name__)


class CoreService:
    def __init__(self, settings: CoreSettings, redis=None, mailer=None, summary=None):
        self.settings = settings
        self.redis = redis or redis_lib.Redis.from_url(settings.redis_url, decode_responses=True)
        self.metrics = Metrics(self.redis, settings.sla_seconds)
        self.mailer = mailer or SmtpMailer(settings.smtp_host, settings.smtp_port, settings.mail_from)
        if summary is None:
            summary = (HttpSummaryClient(settings.summary_url, settings.summary_timeout_s)
                       if settings.summary_mode == "http" else StubSummaryClient())
        self.summary = summary
        self.dispatcher = EventDispatcher(self.redis, summary, self.metrics,
                                          consumer=f"core-{socket.gethostname()}")
        self.tuning = Tuning(settings.send_delay_ms)
        self.pool = WorkerPool(
            self.redis, self._make_worker, self.metrics,
            min_workers=settings.min_workers, max_workers=settings.max_workers,
            autoscale=settings.autoscale, jobs_per_worker=settings.jobs_per_worker,
            interval_s=settings.scale_interval_s,
        )

    def _make_worker(self, name: str) -> EmailWorker:
        return EmailWorker(name, self.redis, self.mailer, self.metrics,
                           max_attempts=self.settings.max_attempts, tuning=self.tuning)

    def start(self) -> None:
        log.info("core starting (summary=%s, smtp=%s:%s)", self.settings.summary_mode,
                 self.settings.smtp_host, self.settings.smtp_port)
        self.dispatcher.start()
        self.pool.start()

    def stop(self) -> None:
        self.dispatcher.stop()
        self.pool.stop()


@lru_cache
def get_core() -> CoreService:
    return CoreService(CoreSettings.from_env())
