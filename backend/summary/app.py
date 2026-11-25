"""FastAPI entry point for the stateless NFL injury news summarizer."""

from contextlib import asynccontextmanager
from typing import Annotated

import requests
import uvicorn
from fastapi import FastAPI, HTTPException, Path
from pydantic import BaseModel, ConfigDict, Field, model_validator

from summaryAPI import generate_summary


class PlayerStatus(BaseModel):
    """Relevant current-status fields derived from the Sleeper player record."""

    model_config = ConfigDict(extra="ignore", str_strip_whitespace=True)

    status: str | None = Field(None, max_length=64)
    injury_status: str | None = Field(None, max_length=64)
    roster_status: str | None = Field(None, max_length=64)
    injury_body_part: str | None = Field(None, max_length=128)
    injury_notes: str | None = Field(None, max_length=4000)
    news_updated: str | int | None = None

    @model_validator(mode="after")
    def require_status_information(self):
        if not any(value is not None for value in self.model_dump().values()):
            raise ValueError("player_status must include at least one status field")
        return self


class Article(BaseModel):
    """Article content supplied by Core; text is treated as untrusted input."""

    model_config = ConfigDict(extra="ignore", str_strip_whitespace=True)

    title: str = Field(min_length=1, max_length=500)
    source: str = Field(min_length=1, max_length=200)
    published_at: str | None = Field(None, max_length=64)
    content: str = Field(min_length=1, max_length=20000)
    url: str | None = Field(None, max_length=2048)


class StatusChange(BaseModel):
    """The injury-status change that triggered the alert; None means no injury designation."""

    model_config = ConfigDict(extra="ignore", str_strip_whitespace=True)

    old: str | None = Field(None, max_length=64)
    new: str | None = Field(None, max_length=64)


class SummaryRequest(BaseModel):
    """Status change, current Sleeper status and selected articles for one player."""

    model_config = ConfigDict(extra="forbid")

    status_change: StatusChange | None = None
    player_status: PlayerStatus
    articles: list[Article] = Field(max_length=20)


class SummaryResponse(BaseModel):
    player_id: str
    article_count: int
    summary: str


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Application lifecycle hook; the stateless service needs no startup work."""
    yield


app = FastAPI(
    title="NFL Injury Summarization Service",
    version="1.0",
    lifespan=lifespan,
)


@app.get("/")
async def root():
    """Health check for probes and developers.

    Reports that the HTTP service is running. It does not call OpenRouter or
    verify that the OpenRouter API key or network connection is available.
    """
    return {
        "service": "NFL Injury Summarization Service",
        "status": "running",
    }


@app.post("/summary/{player_id}", response_model=SummaryResponse)
def summary(
    body: SummaryRequest,
    player_id: Annotated[
        str,
        Path(
            description="Sleeper NFL player ID for the supplied status and articles.",
            min_length=1,
            max_length=32,
            pattern=r"^[A-Za-z0-9]+$",
        ),
    ],
):
    """Summarize Core-supplied injury news for one Sleeper player.

    Core provides the player's current Sleeper status and up to 20 selected
    articles. The Summary service does not fetch from Sleeper or the Data
    component, and does not retain the request. Article text is treated as
    untrusted source material; only supported facts should appear in the
    concise paragraph. The response contains the Sleeper player ID, article
    count, and summary. Invalid IDs or request fields return HTTP 422. An
    absent OpenRouter key returns 503; OpenRouter timeouts return 504, and
    other provider failures return 502. An empty article list returns a
    deterministic no-articles summary without calling OpenRouter.

    Example request body::

        {
          "player_status": {"injury_status": "Questionable", "status": "Active"},
          "articles": [{
            "title": "Practice update",
            "source": "Example Sports",
            "published_at": "2026-11-11T18:00:00Z",
            "content": "Article text supplied by Core.",
            "url": "https://example.test/article"
          }]
        }
    """
    try:
        summary_text = generate_summary(
            player_id=player_id,
            status_change=body.status_change.model_dump() if body.status_change else None,
            player_status=body.player_status.model_dump(exclude_none=True),
            articles=[article.model_dump(exclude_none=True) for article in body.articles],
        )
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except requests.Timeout as exc:
        raise HTTPException(status_code=504, detail="OpenRouter request timed out") from exc
    except (requests.RequestException, KeyError, IndexError, TypeError, ValueError) as exc:
        raise HTTPException(status_code=502, detail="Could not generate injury summary") from exc

    return SummaryResponse(
        player_id=player_id,
        article_count=len(body.articles),
        summary=summary_text,
    )


if __name__ == "__main__":
    uvicorn.run("app:app", host="0.0.0.0", port=8000, reload=True)
