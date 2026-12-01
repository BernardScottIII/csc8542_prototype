import json

import fakeredis
import httpx
import pytest

from app.core.contracts import INJURY_STREAM, InjuryContext, context_key
from app.core.dispatcher import EventDispatcher
from app.core.metrics import Metrics
from app.core.summary_client import (
    HttpSummaryClient,
    StubSummaryClient,
    SummaryError,
    summary_request,
)

# Same shape as data/'s tests/fixtures/sample_context.json, including its news article.
CONTEXT = {
    "event_id": "evt-1", "detected_at": "2026-11-06T14:05:00Z", "season": 2026, "week": 10,
    "player": {"id": "4866", "name": "Saquon Barkley", "team": "PHI", "position": "RB"},
    "change": {"field": "injury_status", "old": "Out", "new": "Questionable"},
    "injury": {"status": "Questionable", "roster_status": "Active", "body_part": "Hamstring",
               "notes": None, "since": "2026-11-06T14:05:00Z", "news_updated": "2026-11-05T22:40:46Z"},
    "stats": None,
    "articles": [
        {"title": "Barkley (hamstring) limited at practice", "source": "Rotowire via ESPN",
         "published_at": "2026-11-06T13:30:00Z",
         "content": "Barkley was a limited participant at Thursday's practice while managing a hamstring injury."},
    ],
    "followers": [
        {"user_id": 1, "email": "user1@example.test", "display_name": "User One"},
    ],
}


def make_ctx(**overrides):
    return InjuryContext.model_validate(CONTEXT | overrides)


def test_request_has_the_status_change_current_status_and_articles():
    assert summary_request(make_ctx()) == {
        "status_change": {"old": "Out", "new": "Questionable"},
        "player_status": {
            "injury_status": "Questionable",
            "roster_status": "Active",
            "injury_body_part": "Hamstring",
            "injury_notes": None,
            "news_updated": "2026-11-05T22:40:46Z",
        },
        "articles": [{
            "title": "Barkley (hamstring) limited at practice",
            "source": "Rotowire via ESPN",
            "published_at": "2026-11-06T13:30:00Z",
            "content": "Barkley was a limited participant at Thursday's practice while managing a hamstring injury.",
        }],
    }


def test_request_keeps_a_cleared_status_as_none():
    ctx = make_ctx(change={"field": "injury_status", "old": "IR", "new": None})
    assert summary_request(ctx)["status_change"] == {"old": "IR", "new": None}


def test_request_has_no_follower_data():
    body = json.dumps(summary_request(make_ctx()))
    assert "followers" not in body and "example.test" not in body


def test_context_from_before_data_added_news_sends_no_articles():
    older = {key: value for key, value in CONTEXT.items() if key != "articles"}
    assert summary_request(InjuryContext.model_validate(older))["articles"] == []


def summary_service(requests, *, status=200, body=None):
    """httpx.Client answering like summary/; records each request."""

    def handler(request):
        requests.append(request)
        reply = body if body is not None else {"player_id": "4866", "article_count": 1, "summary": "  Barkley is back.  "}
        return httpx.Response(status, json=reply)

    return httpx.Client(base_url="http://summary.test", transport=httpx.MockTransport(handler))


def test_http_client_posts_the_request_and_returns_the_summary():
    requests = []
    client = HttpSummaryClient("http://summary.test", client=summary_service(requests))

    assert client.get_summary(make_ctx()) == "Barkley is back."

    (request,) = requests
    assert (request.method, request.url.path) == ("POST", "/summary/4866")
    assert json.loads(request.content) == summary_request(make_ctx())


@pytest.mark.parametrize("status", [422, 502, 503, 504])
def test_summary_service_errors_raise_summary_error(status):
    client = HttpSummaryClient("http://summary.test", client=summary_service([], status=status, body={"detail": "x"}))
    with pytest.raises(SummaryError):
        client.get_summary(make_ctx())


@pytest.mark.parametrize("body", [{"summary": "   "}, {"detail": "no summary key"}])
def test_blank_or_missing_summary_raises_summary_error(body):
    client = HttpSummaryClient("http://summary.test", client=summary_service([], body=body))
    with pytest.raises(SummaryError):
        client.get_summary(make_ctx())


def test_unreachable_summary_service_raises_summary_error():
    def refuse(request):
        raise httpx.ConnectError("connection refused", request=request)

    unreachable = httpx.Client(base_url="http://summary.test", transport=httpx.MockTransport(refuse))
    with pytest.raises(SummaryError):
        HttpSummaryClient("http://summary.test", client=unreachable).get_summary(make_ctx())


def test_stub_names_the_player():
    assert StubSummaryClient().get_summary(make_ctx()) == (
        "[stub] AI summary for Sleeper player 4866 will appear here."
    )


def test_dispatcher_asks_for_the_summary_with_the_events_context():
    r = fakeredis.FakeRedis(decode_responses=True)
    seen = []

    class RecordingSummary:
        def get_summary(self, ctx):
            seen.append(ctx)
            return "summary"

    dispatcher = EventDispatcher(r, RecordingSummary(), Metrics(r))
    dispatcher.ensure_group()
    r.set(context_key("evt-1"), json.dumps(CONTEXT))
    r.xadd(INJURY_STREAM, {"event_id": "evt-1", "player_id": "4866", "context_key": context_key("evt-1"),
                           "detected_at": "2026-11-06T14:05:00Z"})
    dispatcher.poll_once(block=False)

    assert seen == [make_ctx()]
