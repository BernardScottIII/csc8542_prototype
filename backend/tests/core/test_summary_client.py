import json

from app.core.contracts import InjuryContext
from app.core.summary_client import summary_request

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


def test_request_has_the_players_current_status_and_articles():
    assert summary_request(make_ctx()) == {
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


def test_request_has_no_follower_data():
    body = json.dumps(summary_request(make_ctx()))
    assert "followers" not in body and "example.test" not in body


def test_context_from_before_data_added_news_sends_no_articles():
    older = {key: value for key, value in CONTEXT.items() if key != "articles"}
    assert summary_request(InjuryContext.model_validate(older))["articles"] == []
