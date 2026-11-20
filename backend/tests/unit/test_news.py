import json
from datetime import UTC, datetime

from app.data.contracts import NewsArticle
from app.data.news import ROTOWIRE_SOURCE, parse_espn_news
from app.data.stats import parse_id_map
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
