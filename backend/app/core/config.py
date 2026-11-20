import os
from dataclasses import dataclass


def _bool(value: str) -> bool:
    return value.strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class CoreSettings:
    enabled: bool = True
    redis_url: str = "redis://localhost:6379/0"

    # Summary component. "stub" lets core run before summary/ is merged.
    summary_mode: str = "stub"  # "stub" | "http"
    summary_url: str = "http://summary:8000"
    summary_timeout_s: float = 45.0

    smtp_host: str = "localhost"
    smtp_port: int = 1025
    mail_from: str = "alerts@fantasyfootball.test"

    # Worker pool / elasticity experiment knobs.
    min_workers: int = 1
    max_workers: int = 8
    autoscale: bool = True
    jobs_per_worker: int = 10
    scale_interval_s: float = 1.0
    max_attempts: int = 3
    send_delay_ms: int = 0  # artificial per-email cost for load tests

    sla_seconds: float = 120.0

    @classmethod
    def from_env(cls) -> "CoreSettings":
        env = os.getenv
        settings = cls(
            enabled=_bool(env("CORE_ENABLED", "true")),
            redis_url=env("REDIS_URL", cls.redis_url),
            summary_mode=env("SUMMARY_MODE", cls.summary_mode).lower(),
            summary_url=env("SUMMARY_SERVICE_URL", cls.summary_url).rstrip("/"),
            summary_timeout_s=float(env("SUMMARY_TIMEOUT_SECONDS", cls.summary_timeout_s)),
            smtp_host=env("SMTP_HOST", cls.smtp_host),
            smtp_port=int(env("SMTP_PORT", cls.smtp_port)),
            mail_from=env("MAIL_FROM", cls.mail_from),
            min_workers=int(env("CORE_MIN_WORKERS", cls.min_workers)),
            max_workers=int(env("CORE_MAX_WORKERS", cls.max_workers)),
            autoscale=_bool(env("CORE_AUTOSCALE", "true")),
            jobs_per_worker=int(env("CORE_JOBS_PER_WORKER", cls.jobs_per_worker)),
            scale_interval_s=float(env("CORE_SCALE_INTERVAL_SECONDS", cls.scale_interval_s)),
            max_attempts=int(env("CORE_MAX_ATTEMPTS", cls.max_attempts)),
            send_delay_ms=int(env("CORE_SEND_DELAY_MS", cls.send_delay_ms)),
            sla_seconds=float(env("CORE_SLA_SECONDS", cls.sla_seconds)),
        )
        if settings.summary_mode not in {"stub", "http"}:
            raise ValueError("SUMMARY_MODE must be 'stub' or 'http'")
        if not 1 <= settings.min_workers <= settings.max_workers:
            raise ValueError("Need 1 <= CORE_MIN_WORKERS <= CORE_MAX_WORKERS")
        return settings
