"""Settings for the data component, read from environment variables."""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Settings:
    redis_url: str = "redis://localhost:6379/0"
    sqlite_path: str = "data/app.db"            # relative to backend/ when run locally
    sleeper_source: str = "api"                 # "api" or "file:<path to players JSON>"
    poll_interval_seconds: int = 86400          # 0 disables the background poller

    def __post_init__(self) -> None:
        if self.sleeper_source != "api" and not (self.sleeper_source.startswith("file:") and len(self.sleeper_source) > len("file:")):
            raise ValueError(f"SLEEPER_SOURCE must be 'api' or 'file:<path>', got {self.sleeper_source!r}")
        if self.poll_interval_seconds < 0:
            raise ValueError(f"POLL_INTERVAL_SECONDS must be >= 0")

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> Settings:
        env = os.environ if env is None else env
        defaults = cls()
        return cls(
            redis_url=env.get("REDIS_URL", defaults.redis_url),
            sqlite_path=env.get("SQLITE_PATH", defaults.sqlite_path),
            sleeper_source=env.get("SLEEPER_SOURCE", defaults.sleeper_source),
            poll_interval_seconds=int(env.get("POLL_INTERVAL_SECONDS", defaults.poll_interval_seconds)),
        )

    @property
    def source_file(self) -> Path | None:
        """The players JSON for SLEEPER_SOURCE=file:<path>; None for live API."""
        if self.sleeper_source == "api":
            return None
        return Path(self.sleeper_source.removeprefix("file:"))
