import httpx

from app.data.config import Settings
from app.data.deps import build_ingestion_service, get_repo, player_source
from app.data.pipeline import IngestionService
from app.data.repository import FollowRepository, create_session_factory
from app.data.sources import FileSource, SleeperApiSource
from tests.fakes import FIXTURES


def test_file_setting_reads_players_from_that_file():
    settings = Settings(sleeper_source=f"file:{FIXTURES / 'players_slice.json'}")
    source = player_source(settings, httpx.Client())
    assert isinstance(source, FileSource)
    assert "4866" in source.fetch_players()


def test_api_setting_uses_the_live_sleeper_api():
    assert isinstance(player_source(Settings(sleeper_source="api"), httpx.Client()), SleeperApiSource)


def test_get_repo_opens_the_configured_database(tmp_path):
    repo_dependency = get_repo(Settings(sqlite_path=str(tmp_path / "data" / "app.db")))
    repo = next(repo_dependency)
    repo.create_user("ally@example.test", "Ally")
    repo_dependency.close()
    assert (tmp_path / "data" / "app.db").exists()

def test_ingestion_service_builds_from_real_adapters(tmp_path):
    # Building connects to nothing: Redis and HTTP are only used once the service runs.
    settings = Settings(sqlite_path=str(tmp_path / "app.db"))
    with create_session_factory(settings.sqlite_path)() as session:
        service = build_ingestion_service(settings, FollowRepository(session))
    assert isinstance(service, IngestionService)
