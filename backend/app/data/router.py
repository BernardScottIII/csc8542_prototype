"""Thin HTTP routes for users, follows, Sleeper import, player search and polling."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import asdict

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.exc import IntegrityError

from app.data.cache import SnapshotMeta, SnapshotStore
from app.data.deps import (
    get_ingestion_service,
    get_league_client,
    get_repo,
    get_snapshot_store,
    get_state,
)
from app.data.league import SleeperLeagueClient, SleeperUserNotFound, import_sleeper_follows
from app.data.pipeline import IngestionService, RunResult
from app.data.repository import FollowRepository, User
from app.data.sources import NflState

router = APIRouter()

SleeperPlayerId = Field(min_length=1, max_length=32, pattern=r"^[A-Za-z0-9]+$")


class UserIn(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    display_name: str = Field(min_length=1, max_length=100)


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    email: str
    display_name: str
    sleeper_username: str | None


class FollowIn(BaseModel):
    player_id: str = SleeperPlayerId


class FollowOut(BaseModel):
    player_id: str
    source: str


class ImportIn(BaseModel):
    sleeper_username: str = Field(min_length=1, max_length=64)


class PlayerOut(BaseModel):
    player_id: str
    name: str
    team: str
    position: str
    injury_status: str | None


class StatusOut(BaseModel):
    snapshot: SnapshotMeta | None


def _user_or_404(repo: FollowRepository, user_id: int) -> User:
    user = repo.get_user(user_id)
    if user is None:
        raise HTTPException(status_code=404, detail="User not found")
    return user


@router.post("/users", status_code=201, response_model=UserOut)
def create_user(body: UserIn, repo: FollowRepository = Depends(get_repo)) -> User:
    try:
        return repo.create_user(body.email, body.display_name)
    except IntegrityError:   # the request's session is closed (rolled back) after this
        raise HTTPException(status_code=409, detail="Email already registered") from None


@router.get("/users/{user_id}", response_model=UserOut)
def get_user(user_id: int, repo: FollowRepository = Depends(get_repo)) -> User:
    return _user_or_404(repo, user_id)


@router.post("/users/{user_id}/follows", status_code=201, response_model=FollowOut)
def follow(user_id: int, body: FollowIn, repo: FollowRepository = Depends(get_repo)) -> FollowOut:
    _user_or_404(repo, user_id)
    repo.follow(user_id, body.player_id)
    return FollowOut(player_id=body.player_id, source="manual")


@router.delete("/users/{user_id}/follows/{player_id}", status_code=204)
def unfollow(user_id: int, player_id: str, repo: FollowRepository = Depends(get_repo)) -> Response:
    if not repo.unfollow(user_id, player_id):
        raise HTTPException(status_code=404, detail="Not following that player")
    return Response(status_code=204)


@router.get("/users/{user_id}/follows", response_model=list[FollowOut])
def list_follows(user_id: int, repo: FollowRepository = Depends(get_repo)) -> list[FollowOut]:
    _user_or_404(repo, user_id)
    return [
        FollowOut(player_id=player_id, source=source)
        for player_id, source in sorted(repo.follows_of(user_id).items())
    ]


@router.post("/users/{user_id}/import-sleeper")
def import_sleeper(
    user_id: int,
    body: ImportIn,
    repo: FollowRepository = Depends(get_repo),
    league_client: SleeperLeagueClient = Depends(get_league_client),
    state: Callable[[], NflState] = Depends(get_state),
) -> dict[str, int]:
    _user_or_404(repo, user_id)
    try:
        result = import_sleeper_follows(repo, league_client, user_id, body.sleeper_username, state().season)
    except SleeperUserNotFound:
        raise HTTPException(status_code=404, detail="Sleeper user not found") from None
    return asdict(result)


@router.get("/players/search", response_model=list[PlayerOut])
def search_players(
    q: str = Query(min_length=2, max_length=50),
    store: SnapshotStore = Depends(get_snapshot_store),
) -> list[PlayerOut]:
    """Case-insensitive name search over the stored snapshot (empty before the first refresh)."""
    needle = q.casefold()
    matches = sorted(
        (p for p in store.load().values() if needle in p.name.casefold()), key=lambda p: p.name
    )
    return [
        PlayerOut(player_id=p.player_id, name=p.name, team=p.team, position=p.position,
                  injury_status=p.injury_status)
        for p in matches[:20]
    ]


@router.post("/data/refresh", response_model=RunResult)
def refresh(service: IngestionService = Depends(get_ingestion_service)) -> RunResult:
    return service.run_once()


@router.get("/data/status", response_model=StatusOut)
def status(store: SnapshotStore = Depends(get_snapshot_store)) -> StatusOut:
    return StatusOut(snapshot=store.meta())
