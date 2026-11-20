import json
from datetime import UTC, datetime, timedelta

import fakeredis
import pytest

from app.core.contracts import (
    INJURY_STREAM,
    NOTIFY_DEAD,
    NOTIFY_QUEUE,
    NotificationJob,
    context_key,
)
from app.core.dispatcher import EventDispatcher
from app.core.mailer import build_message
from app.core.metrics import Metrics
from app.core.summary_client import StubSummaryClient, SummaryError
from app.core.workers import EmailWorker, WorkerPool

DETECTED = datetime(2026, 11, 6, 14, 5, tzinfo=UTC)

# Same shape as data/'s tests/fixtures/sample_context.json.
SAMPLE_CONTEXT = {
    "event_id": "evt-1", "detected_at": "2026-11-06T14:05:00Z", "season": 2026, "week": 10,
    "player": {"id": "4866", "name": "Saquon Barkley", "team": "PHI", "position": "RB"},
    "change": {"field": "injury_status", "old": "Out", "new": "Questionable"},
    "injury": {"status": "Questionable", "roster_status": "Active", "body_part": "Hamstring",
               "notes": None, "since": "2026-11-06T14:05:00Z", "news_updated": None},
    "stats": None,
    "followers": [
        {"user_id": 1, "email": "user1@example.test", "display_name": "User One"},
        {"user_id": 2, "email": "user2@example.test", "display_name": "User Two"},
    ],
}


@pytest.fixture
def r():
    return fakeredis.FakeRedis(decode_responses=True)


@pytest.fixture
def metrics(r):
    return Metrics(r)


def publish(r, ctx=SAMPLE_CONTEXT):
    key = context_key(ctx["event_id"])
    r.set(key, json.dumps(ctx))
    r.xadd(INJURY_STREAM, {"event_id": ctx["event_id"], "player_id": ctx["player"]["id"],
                           "context_key": key, "detected_at": ctx["detected_at"]})


class FailingSummary:
    def get_summary(self, player_id):
        raise SummaryError("down")


class RecordingMailer:
    def __init__(self, fail_times=0):
        self.sent, self.fail_times = [], fail_times

    def send(self, job):
        if self.fail_times:
            self.fail_times -= 1
            raise ConnectionRefusedError("smtp down")
        self.sent.append(job)


def make_job(**kw):
    base = dict(event_id="evt-1", player_id="4866", player_name="Saquon Barkley", team="PHI",
                position="RB", old_status="Out", new_status="Questionable", summary="s",
                to_email="u@example.test", to_name="U", detected_at=DETECTED)
    return NotificationJob(**(base | kw))


def test_dispatcher_fans_out_one_job_per_follower(r, metrics):
    d = EventDispatcher(r, StubSummaryClient(), metrics)
    d.ensure_group()
    publish(r)
    assert d.poll_once(block=False) == 1
    jobs = [NotificationJob.model_validate_json(j) for j in r.lrange(NOTIFY_QUEUE, 0, -1)]
    assert [j.to_email for j in jobs] == ["user1@example.test", "user2@example.test"]
    assert all(j.summary_ok and "4866" in j.summary for j in jobs)
    assert r.xpending(INJURY_STREAM, "core")["pending"] == 0


def test_dispatcher_uses_fallback_when_summary_down(r, metrics):
    d = EventDispatcher(r, FailingSummary(), metrics)
    d.ensure_group()
    publish(r)
    d.poll_once(block=False)
    job = NotificationJob.model_validate_json(r.lindex(NOTIFY_QUEUE, 0))
    assert not job.summary_ok
    assert "Out to Questionable" in job.summary and "Hamstring" in job.summary
    assert metrics.snapshot()["counters"]["summary_failures"] == 1


def test_dispatcher_acks_event_with_missing_context(r, metrics):
    d = EventDispatcher(r, StubSummaryClient(), metrics)
    d.ensure_group()
    r.xadd(INJURY_STREAM, {"event_id": "x", "player_id": "1", "context_key": context_key("x"),
                           "detected_at": "2026-11-06T14:05:00Z"})
    d.poll_once(block=False)
    assert r.llen(NOTIFY_QUEUE) == 0
    assert r.xpending(INJURY_STREAM, "core")["pending"] == 0


def test_group_created_after_publish_still_sees_event(r, metrics):
    publish(r)
    d = EventDispatcher(r, StubSummaryClient(), metrics)
    d.ensure_group()
    d.ensure_group()  # idempotent
    assert d.poll_once(block=False) == 1


def test_worker_sends_and_records_latency(r, metrics):
    mailer = RecordingMailer()
    r.rpush(NOTIFY_QUEUE, make_job(detected_at=datetime.now(UTC) - timedelta(seconds=5)).model_dump_json())
    assert EmailWorker("w", r, mailer, metrics).process_one()
    snap = metrics.snapshot()
    assert len(mailer.sent) == 1 and snap["counters"]["sent"] == 1
    assert 5 <= snap["latency_s"]["p95"] < 10
    assert snap["pct_within_sla"] == 100.0


def test_worker_retries_then_dead_letters(r, metrics):
    mailer = RecordingMailer(fail_times=10)
    w = EmailWorker("w", r, mailer, metrics, max_attempts=2)
    r.rpush(NOTIFY_QUEUE, make_job().model_dump_json())
    w.process_one()
    assert r.llen(NOTIFY_QUEUE) == 1  # requeued
    w.process_one()
    assert r.llen(NOTIFY_QUEUE) == 0 and r.llen(NOTIFY_DEAD) == 1
    snap = metrics.snapshot()
    assert snap["counters"] == {"retried": 1, "failed": 1}
    assert snap["failure_rate"] == 1.0


class FakeWorker:
    def __init__(self, name):
        self.name, self.stopped = name, False

    def start(self):
        pass

    def signal_stop(self):
        self.stopped = True

    def join(self, timeout=None):
        pass


def test_pool_autoscale_targets(r, metrics):
    pool = WorkerPool(r, FakeWorker, metrics, min_workers=1, max_workers=5,
                      autoscale=True, jobs_per_worker=10)
    pool.scale_to(1)
    assert pool.desired(0) == 1
    assert pool.desired(35) == 4
    assert pool.desired(1000) == 5
    pool.scale_to(5)
    assert pool.desired(0) == 4  # one step down per tick
    assert pool.set_fixed(3) == 3 and not pool.autoscale
    assert len(metrics.snapshot()["scaling_events"]) == 3


def test_email_content():
    msg = build_message(make_job(summary="Barkley returned to practice."), "alerts@x.test")
    assert msg["Subject"] == "Injury update: Saquon Barkley (PHI RB) Out -> Questionable"
    assert msg["To"] == "U <u@example.test>"
    assert "Barkley returned to practice." in msg.get_body(("plain",)).get_content()
    html = msg.get_body(("html",)).get_content()
    assert "Barkley returned to practice." in html and "Questionable" in html


def test_email_html_escapes_untrusted_text():
    msg = build_message(make_job(summary="<script>x</script>"), "alerts@x.test")
    assert "<script>" not in msg.get_body(("html",)).get_content()
