"""Core HTTP surface: status/metrics for the experiments, worker controls, and a
simulator that publishes events exactly like data/ does (for standalone and Locust runs)."""

import json
import uuid

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from app.core.contracts import (
    CONTEXT_TTL_SECONDS,
    INJURY_STREAM,
    NOTIFY_QUEUE,
    context_key,
    utcnow,
)
from app.core.service import CoreService, get_core

router = APIRouter(prefix="/core", tags=["core"])


class SimulateIn(BaseModel):
    player_id: str = Field("4866", pattern=r"^[A-Za-z0-9]{1,32}$")
    player_name: str = "Saquon Barkley"
    team: str | None = "PHI"
    position: str = "RB"
    old_status: str | None = "Out"
    new_status: str | None = "Questionable"
    followers: int = Field(1, ge=0, le=1000)
    email_domain: str = "example.test"


class WorkersIn(BaseModel):
    fixed: int | None = Field(None, ge=1, le=64, description="Pin to N workers (disables autoscale)")
    autoscale_min: int | None = Field(None, ge=1, le=64)
    autoscale_max: int | None = Field(None, ge=1, le=64)
    send_delay_ms: int | None = Field(None, ge=0, le=10_000,
                                      description="Artificial per-email cost for load tests")


@router.get("/status")
def status(core: CoreService = Depends(get_core)):
    s = core.settings
    return {
        "dispatcher_alive": core.dispatcher.alive,
        "workers": core.pool.size,
        "autoscale": core.pool.autoscale,
        "min_workers": core.pool.min_workers,
        "max_workers": core.pool.max_workers,
        "queue_depth": core.redis.llen(NOTIFY_QUEUE),
        "send_delay_ms": core.tuning.send_delay_ms,
        "summary_mode": s.summary_mode,
        "smtp": f"{s.smtp_host}:{s.smtp_port}",
    }


@router.get("/metrics")
def metrics(core: CoreService = Depends(get_core)):
    return core.metrics.snapshot() | {"workers": core.pool.size}


@router.post("/metrics/reset", status_code=204)
def reset_metrics(core: CoreService = Depends(get_core)):
    core.metrics.reset()


@router.post("/workers")
def set_workers(body: WorkersIn, core: CoreService = Depends(get_core)):
    if body.send_delay_ms is not None:
        core.tuning.send_delay_ms = body.send_delay_ms
    if body.fixed is not None:
        core.pool.set_fixed(body.fixed)
    elif body.autoscale_min is not None and body.autoscale_max is not None:
        core.pool.set_autoscale(body.autoscale_min, max(body.autoscale_min, body.autoscale_max))
    return status(core)


@router.post("/simulate", status_code=202)
def simulate(body: SimulateIn, core: CoreService = Depends(get_core)):
    """Publish a fake injury event in data/'s format (context key + stream entry)."""
    event_id = str(uuid.uuid4())
    detected_at = utcnow()
    ctx = {
        "event_id": event_id,
        "detected_at": detected_at.isoformat(),
        "season": detected_at.year,
        "week": 0,
        "player": {"id": body.player_id, "name": body.player_name,
                   "team": body.team, "position": body.position},
        "change": {"field": "injury_status", "old": body.old_status, "new": body.new_status},
        "injury": {"status": body.new_status, "roster_status": "Active", "body_part": None,
                   "notes": None, "since": detected_at.isoformat(), "news_updated": None},
        "stats": None,
        "followers": [
            {"user_id": i, "email": f"user{i}@{body.email_domain}", "display_name": f"User {i}"}
            for i in range(1, body.followers + 1)
        ],
    }
    key = context_key(event_id)
    pipe = core.redis.pipeline()
    pipe.set(key, json.dumps(ctx), ex=CONTEXT_TTL_SECONDS)
    pipe.xadd(INJURY_STREAM, {"event_id": event_id, "player_id": body.player_id,
                              "context_key": key, "detected_at": detected_at.isoformat()})
    pipe.execute()
    return {"event_id": event_id, "followers": body.followers}
