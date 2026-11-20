from datetime import UTC, datetime

import fakeredis
import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient

from app.data.cache import EventPublisher, SnapshotStore
from app.data.deps import (
    get_ingestion_service,
    get_league_client,
    get_repo,
    get_snapshot_store,
    get_state,
)
from app.data.league import SleeperLeagueClient
from app.data.news import NullNews
from app.data.pipeline import IngestionService
from app.data.repository import FollowRepository, create_session_factory
from app.data.router import router
from app.data.sources import FileSource, NflState
from app.data.stats import NullStats
from tests.fakes import FIXTURES, OWNED_PLAYER_IDS, league_routes, sleeper_client

STATE = NflState(season=2026, week=9)


@pytest.fixture
def client(tmp_path):
    session_factory = create_session_factory(tmp_path / "api.db")
    store = SnapshotStore(fakeredis.FakeRedis(decode_responses=True))

    def repo_override():
        with session_factory() as session:
            yield FollowRepository(session)

    def ingestion_override(repo=Depends(get_repo)):
        return IngestionService(
            source=FileSource(FIXTURES / "players_before.json"),
            state=lambda: STATE,
            store=store,
            publisher=EventPublisher(fakeredis.FakeRedis(decode_responses=True)),
            follows=repo,
            stats=NullStats(),
            news=NullNews(),
            clock=lambda: datetime(2026, 11, 9, 12, 0, tzinfo=UTC),
        )

    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_repo] = repo_override
    app.dependency_overrides[get_snapshot_store] = lambda: store
    sleeper_routes = {**league_routes(), "/v1/user/nobody": None}   # Sleeper: unknown user -> null
    app.dependency_overrides[get_league_client] = lambda: SleeperLeagueClient(sleeper_client(sleeper_routes))
    app.dependency_overrides[get_state] = lambda: (lambda: STATE)
    app.dependency_overrides[get_ingestion_service] = ingestion_override
    return TestClient(app)


@pytest.fixture
def user_id(client):
    response = client.post("/users", json={"email": "ally@example.test", "display_name": "Ally"})
    assert response.status_code == 201
    return response.json()["id"]


def test_create_and_get_user(client, user_id):
    assert client.get(f"/users/{user_id}").json() == {
        "id": user_id, "email": "ally@example.test", "display_name": "Ally", "sleeper_username": None,
    }
    assert client.get(f"/users/{user_id + 1}").status_code == 404


def test_duplicate_email_is_a_conflict(client, user_id):
    response = client.post("/users", json={"email": "ally@example.test", "display_name": "Again"})
    assert response.status_code == 409


def test_follow_list_and_unfollow(client, user_id):
    assert client.post(f"/users/{user_id}/follows", json={"player_id": "4866"}).status_code == 201
    assert client.get(f"/users/{user_id}/follows").json() == [{"player_id": "4866", "source": "manual"}]
    assert client.delete(f"/users/{user_id}/follows/4866").status_code == 204
    assert client.delete(f"/users/{user_id}/follows/4866").status_code == 404
    assert client.get(f"/users/{user_id}/follows").json() == []


@pytest.mark.parametrize("player_id", [4866, "48 66", ""])
def test_player_id_must_be_a_sleeper_id_string(client, user_id, player_id):
    assert client.post(f"/users/{user_id}/follows", json={"player_id": player_id}).status_code == 422


def test_routes_for_unknown_user_return_404(client):
    assert client.post("/users/99/follows", json={"player_id": "4866"}).status_code == 404
    assert client.get("/users/99/follows").status_code == 404
    assert client.post("/users/99/import-sleeper", json={"sleeper_username": "ally_ff"}).status_code == 404


def test_import_sleeper_follows(client, user_id):
    response = client.post(f"/users/{user_id}/import-sleeper", json={"sleeper_username": "ally_ff"})
    assert response.json() == {"leagues": 1, "players_imported": len(OWNED_PLAYER_IDS), "players_removed": 0}
    assert client.get(f"/users/{user_id}").json()["sleeper_username"] == "ally_ff"
    follows = client.get(f"/users/{user_id}/follows").json()
    assert {f["player_id"] for f in follows} == OWNED_PLAYER_IDS
    assert {f["source"] for f in follows} == {"sleeper"}


def test_import_unknown_sleeper_username_returns_404(client, user_id):
    response = client.post(f"/users/{user_id}/import-sleeper", json={"sleeper_username": "nobody"})
    assert response.status_code == 404


def test_refresh_then_status_and_search(client):
    assert client.get("/data/status").json() == {"snapshot": None}

    assert client.post("/data/refresh").json() == {"baseline": True, "players": 9, "events": []}

    assert client.get("/data/status").json() == {
        "snapshot": {"updated_at": "2026-11-09T12:00:00Z", "season": 2026, "week": 9, "players": 9},
    }
    assert client.get("/players/search", params={"q": "BARK"}).json() == [{
        "player_id": "4866", "name": "Saquon Barkley", "team": "PHI", "position": "RB",
        "injury_status": "Questionable",
    }]
    assert client.get("/players/search", params={"q": "b"}).status_code == 422
