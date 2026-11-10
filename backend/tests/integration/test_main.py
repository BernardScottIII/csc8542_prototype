import pytest
from fastapi.testclient import TestClient

from app.data.deps import get_settings
from app.main import app


@pytest.fixture
def no_polling(monkeypatch):
    monkeypatch.setenv("POLL_INTERVAL_SECONDS", "0")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def test_app_starts_without_polling_and_mounts_data_routes(no_polling):
    with TestClient(app) as client:
        assert client.get("/").status_code == 200
        paths = client.get("/openapi.json").json()["paths"]
    assert {"/users", "/data/refresh", "/data/status", "/players/search"} <= paths.keys()
