# app.py

import uvicorn

from contextlib import asynccontextmanager

import requests
from fastapi import FastAPI, HTTPException, Path

from dataClient import get_injury_reports
from summaryAPI import generate_summary


@asynccontextmanager
async def lifespan(app: FastAPI):
    print("Summarization service started")
    yield
    print("Summarization service stopped")


app = FastAPI(
    title="NFL Injury Summarization Service",
    version="1.0",
    lifespan=lifespan
)


@app.get("/")
async def root():
    """Health check for probes and developers.

    Returns the service name and a running status. This endpoint does not
    contact the ingestion service or OpenRouter and does not imply that their
    dependencies are reachable.
    """
    return {
        "service": "NFL Injury Summarization Service",
        "status": "running"
    }


@app.get("/summary/{player_id}")
def summary(
    player_id: str = Path(
        description="Sleeper NFL player ID, supplied as the ID string Sleeper uses.",
        min_length=1,
        max_length=32,
        pattern=r"^[A-Za-z0-9]+$",
    )
):
    """Return a concise summary of injury reports for one Sleeper player.

    The route accepts a Sleeper player ID in the path, asks the ingestion
    service for that player's normalized reports, verifies the returned
    records are scoped to the requested ID, then summarizes them with
    OpenRouter. The response includes the number of matching reports and the
    summary paragraph. A player with no reports receives a successful response
    with ``report_count`` set to zero. Invalid ID syntax returns HTTP 422;
    unavailable or malformed upstream responses return an appropriate 502,
    503, or 504 error. Player existence cannot yet be checked until ingestion
    exposes the planned lookup interface.
    """
    try:
        ingestion_reports = get_injury_reports(player_id)
    except requests.Timeout as exc:
        raise HTTPException(status_code=504, detail="Ingestion service timed out") from exc
    except requests.RequestException as exc:
        raise HTTPException(status_code=502, detail="Could not retrieve injury reports") from exc

    if not isinstance(ingestion_reports, list) or any(
        not isinstance(report, dict) for report in ingestion_reports
    ):
        raise HTTPException(
            status_code=502,
            detail="Ingestion service returned an invalid reports payload",
        )

    reports = [
        report for report in ingestion_reports
        if str(report.get("player_id", "")) == player_id
    ]

    try:
        summary_text = generate_summary(reports, player_id)
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except requests.Timeout as exc:
        raise HTTPException(status_code=504, detail="OpenRouter request timed out") from exc
    except (requests.RequestException, KeyError, IndexError, TypeError, ValueError) as exc:
        raise HTTPException(status_code=502, detail="Could not generate injury summary") from exc

    return {
        "report_count": len(reports),
        "summary": summary_text
    }


if __name__ == "__main__":
    uvicorn.run(
        "app:app",
        host="0.0.0.0",
        port=8000,
        reload=True
    )
