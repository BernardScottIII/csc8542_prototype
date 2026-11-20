import json
from datetime import UTC, datetime, timedelta

import httpx
import pytest

from app.data.contracts import NewsArticle
from app.data.news import (
    ESPN_NEWS_URL,
    ROTOWIRE_SOURCE,
    EspnNews,
    NullNews,
    parse_espn_news,
)
from app.data.stats import ID_MAP_URL, parse_id_map
from tests.fakes import FIXTURES

# A made-up ESPN fantasy news response in the real one's shape: two Rotowire items, a full
# ESPN story (league-wide HTML, skipped) and a Rotowire item with no text (skipped).
ESPN_NEWS = json.loads((FIXTURES / "espn_news_sample.json").read_text())

NEWEST = NewsArticle(
    title="Barkley (hamstring) limited at practice",
    source=ROTOWIRE_SOURCE,
    published_at=datetime(2026, 11, 6, 13, 30, tzinfo=UTC),
    content="Barkley was a limited participant at Thursday's practice while managing a hamstring injury.",
)
OLDER = NewsArticle(
    title="Barkley (hamstring) sits out practice",
    source=ROTOWIRE_SOURCE,
    published_at=datetime(2026, 11, 5, 21, 10, tzinfo=UTC),
    content="Barkley did not practice Wednesday because of a hamstring injury.",
)


def test_rotowire_items_become_articles_in_espn_order():
    assert parse_espn_news(ESPN_NEWS) == [NEWEST, OLDER]


def test_empty_or_missing_feed_has_no_articles():
    assert parse_espn_news({"feed": []}) == []
    assert parse_espn_news({}) == []


def test_id_map_can_link_sleeper_ids_to_espn_ids():
    ids = parse_id_map((FIXTURES / "ids_sample.csv").read_text(), column="espn_id")
    assert ids == {"4866": "3929630", "9509": "4430807", "4881": "3916387", "13603": "4691889"}


class Clock:
    def __init__(self):
        self.now = datetime(2026, 11, 9, 12, 0, tzinfo=UTC)

    def __call__(self):
        return self.now


def espn_client(requests, *, news_status=200, map_status=200):
    """Serves the ID map sample and the ESPN news sample; anything else gets 404."""
    ids_csv = (FIXTURES / "ids_sample.csv").read_text()

    def handler(request):
        requests.append(request)
        if str(request.url) == ID_MAP_URL:
            return httpx.Response(map_status, text=ids_csv)
        if str(request.url).startswith(f"{ESPN_NEWS_URL}?"):
            return httpx.Response(news_status, json=ESPN_NEWS)
        return httpx.Response(404)

    return httpx.Client(transport=httpx.MockTransport(handler))


def test_recent_news_looks_up_the_players_espn_id():
    requests = []
    news = EspnNews(espn_client(requests), clock=Clock(), timeout=7.5)

    assert news.recent_news("4866") == [NEWEST, OLDER]

    map_request, news_request = requests
    assert str(map_request.url) == ID_MAP_URL
    assert dict(news_request.url.params) == {"playerId": "3929630", "limit": "20"}
    assert all(r.extensions["timeout"] == httpx.Timeout(7.5).as_dict() for r in requests)


def test_limit_keeps_only_the_newest_articles():
    news = EspnNews(espn_client([]), clock=Clock(), limit=1)
    assert news.recent_news("4866") == [NEWEST]


def test_player_without_an_espn_id_has_no_news_and_espn_is_not_called():
    requests = []
    news = EspnNews(espn_client(requests), clock=Clock())
    assert news.recent_news("PHI") == []
    assert [str(r.url) for r in requests] == [ID_MAP_URL]


def test_id_map_downloads_once_per_day():
    requests, clock = [], Clock()
    news = EspnNews(espn_client(requests), clock=clock)
    news.recent_news("4866")
    news.recent_news("9509")
    assert sum(str(r.url) == ID_MAP_URL for r in requests) == 1
    clock.now += timedelta(hours=25)
    news.recent_news("4866")
    assert sum(str(r.url) == ID_MAP_URL for r in requests) == 2


@pytest.mark.parametrize("failing", ["news_status", "map_status"])
def test_espn_or_id_map_failure_returns_no_news_without_raising(failing):
    news = EspnNews(espn_client([], **{failing: 503}), clock=Clock())
    assert news.recent_news("4866") == []


def test_null_news_has_none():
    assert NullNews().recent_news("4866") == []
