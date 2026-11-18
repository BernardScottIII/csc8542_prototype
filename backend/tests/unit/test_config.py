from pathlib import Path

import pytest

from app.data.config import Settings


def test_reads_and_types_environment_values():
    settings = Settings.from_env({
        "REDIS_URL": "redis://redis:6379/0",
        "SQLITE_PATH": "/app/data/app.db",
        "SLEEPER_SOURCE": "file:tests/fixtures/players_before.json",
        "POLL_INTERVAL_SECONDS": "600",
    })
    assert settings.redis_url == "redis://redis:6379/0"
    assert settings.sqlite_path == "/app/data/app.db"
    assert settings.poll_interval_seconds == 600
    assert settings.source_file == Path("tests/fixtures/players_before.json")


def test_missing_variables_fall_back_to_defaults():
    assert Settings.from_env({}) == Settings()


def test_api_source_has_no_file():
    assert Settings(sleeper_source="api").source_file is None


@pytest.mark.parametrize("source", ["file:", "players.json", "API"])
def test_invalid_sleeper_source_rejected(source):
    with pytest.raises(ValueError):
        Settings(sleeper_source=source)


def test_negative_poll_interval_rejected():
    with pytest.raises(ValueError):
        Settings.from_env({"POLL_INTERVAL_SECONDS": "-1"})
