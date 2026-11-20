import json
from datetime import UTC, datetime

import pytest

from app.data.contracts import (
    Change,
    Follower,
    InjuryContext,
    InjuryDetails,
    InjuryEvent,
    NewsArticle,
    PlayerRef,
)
from app.data.detector import next_snapshot
from app.data.normalize import normalize_players
from app.data.pipeline import IngestionService
from app.data.sources import FileSource, NflState
from tests.fakes import FIXTURES

T0 = datetime(2026, 11, 5, 23, 0, tzinfo=UTC)
T1 = datetime(2026, 11, 6, 23, 0, tzinfo=UTC)
ALLY = Follower(user_id=1, email="ally@example.test", display_name="Ally")
SAM = Follower(user_id=2, email="sam@example.test", display_name="Sam")
ARTICLE = NewsArticle(
    title="Barkley (hamstring) ruled out",
    source="Rotowire via ESPN",
    published_at=datetime(2026, 11, 6, 21, 0, tzinfo=UTC),
    content="Barkley has been ruled out for Sunday's game because of a hamstring injury.",
)

class FakeStore:
    def __init__(self, log, snapshot=None):
        self.log, self.snapshot, self.meta = log, snapshot or {}, None

    def load(self):
        return dict(self.snapshot)

    def save(self, snapshot, *, updated_at, season, week):
        self.log.append("save")
        self.snapshot, self.meta = dict(snapshot), (updated_at, season, week)


class FakePublisher:
    def __init__(self, log, fail=False):
        self.log, self.fail, self.contexts = log, fail, []

    def publish(self, context):
        if self.fail:
            raise ConnectionError("redis down")
        self.log.append("publish")
        self.contexts.append(context)
        return InjuryEvent.from_context(context)


class FakeFollows:
    def __init__(self, followers):
        self.followers = followers

    def followed_player_ids(self):
        return set(self.followers)

    def followers_of(self, player_id):
        return self.followers.get(player_id, [])


class FakeStats:
    def __init__(self, fail=False):
        self.fail = fail

    def recent_stats(self, player, season, week):
        if self.fail:
            raise RuntimeError("stats exploded")
        return []

class FakeNews:
    def __init__(self, fail=False):
        self.fail = fail

    def recent_news(self, player_id):
        if self.fail:
            raise RuntimeError("news exploded")
        return [ARTICLE] if player_id == "4866" else []


def baseline_snapshot():
    return next_snapshot({}, normalize_players(json.loads((FIXTURES / "players_before.json").read_text())), T0)


def make_service(log, *, fixture, store, publisher=None, stats=None, news=None, now=T1):
    ids = iter(f"evt-{n}" for n in range(1, 100))
    return IngestionService(
        source=FileSource(FIXTURES / fixture),
        state=lambda: NflState(season=2026, week=9),
        store=store,
        publisher=publisher or FakePublisher(log),
        follows=FakeFollows({"4866": [ALLY, SAM], "9509": [ALLY], "2216": [ALLY]}),
        stats=stats or FakeStats(),
        news=news or FakeNews(),
        clock=lambda: now,
        new_id=lambda: next(ids),
    )


def test_baseline_run_saves_snapshot_and_publishes_nothing():
    log = []
    store, publisher = FakeStore(log), FakePublisher(log)
    result = make_service(log, fixture="players_before.json", store=store, publisher=publisher, now=T0).run_once()
    assert (result.baseline, result.players, result.events) == (True, 9, [])
    assert publisher.contexts == []
    assert store.snapshot == baseline_snapshot()
    assert store.meta == (T0, 2026, 9)


def test_change_run_publishes_full_context_for_followed_changes():
    log = []
    store, publisher = FakeStore(log, baseline_snapshot()), FakePublisher(log)
    result = make_service(log, fixture="players_after.json", store=store, publisher=publisher).run_once()

    assert [c.player.id for c in publisher.contexts] == ["4866", "9509"]   # 2216 changed status only
    assert result.events == [InjuryEvent.from_context(c) for c in publisher.contexts]
    assert publisher.contexts[0] == InjuryContext(
        event_id="evt-1",
        detected_at=T1,
        season=2026,
        week=9,
        player=PlayerRef(id="4866", name="Saquon Barkley", team="PHI", position="RB"),
        change=Change(field="injury_status", old="Questionable", new="Out"),
        injury=InjuryDetails(
            status="Out",
            roster_status="Active",
            body_part="Hamstring",
            notes=None,
            since=T1,
            news_updated=datetime(2026, 11, 6, 22, 0, tzinfo=UTC),
        ),
        stats=[],
        articles=[ARTICLE],
        followers=[ALLY, SAM],
    )
    assert publisher.contexts[1].articles == []         # no news for player 9509


def test_snapshot_is_saved_last_with_injury_since_carried_forward():
    log = []
    store = FakeStore(log, baseline_snapshot())
    make_service(log, fixture="players_after.json", store=store).run_once()
    assert log == ["publish", "publish", "save"]
    assert store.snapshot["2216"].injury_since == T0      # still Questionable
    assert store.snapshot["4866"].injury_since == T1      # Questionable -> Out


def test_stats_failure_still_publishes_with_null_stats():
    log = []
    publisher = FakePublisher(log)
    make_service(
        log, fixture="players_after.json", store=FakeStore(log, baseline_snapshot()),
        publisher=publisher, stats=FakeStats(fail=True),
    ).run_once()
    assert [c.stats for c in publisher.contexts] == [None, None]

def test_news_failure_still_publishes_with_no_articles():
    log = []
    publisher = FakePublisher(log)
    make_service(
        log, fixture="players_after.json", store=FakeStore(log, baseline_snapshot()),
        publisher=publisher, news=FakeNews(fail=True),
    ).run_once()
    assert [c.articles for c in publisher.contexts] == [[], []]

def test_publish_failure_keeps_the_old_snapshot_so_the_next_run_retries():
    log = []
    store = FakeStore(log, baseline_snapshot())
    service = make_service(
        log, fixture="players_after.json", store=store, publisher=FakePublisher(log, fail=True)
    )
    with pytest.raises(ConnectionError):
        service.run_once()
    assert store.snapshot == baseline_snapshot()
