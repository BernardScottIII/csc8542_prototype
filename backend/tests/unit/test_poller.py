import asyncio
from datetime import UTC, datetime, timedelta

import pytest

from app.data.cache import SnapshotMeta
from app.data.poller import initial_delay, poll_forever

NOW = datetime(2026, 11, 9, 12, 0, tzinfo=UTC)
DAY = 86400


class StopLoop(Exception):
    pass


def fake_sleep(delays, stop_after):
    async def sleep(seconds):
        delays.append(seconds)
        if len(delays) >= stop_after:
            raise StopLoop

    return sleep


def test_waits_initial_delay_then_runs_every_interval():
    delays, runs = [], []
    with pytest.raises(StopLoop):
        asyncio.run(poll_forever(lambda: runs.append(1), 600, initial_delay=30, sleep=fake_sleep(delays, 3)))
    assert delays == [30, 600, 600]
    assert len(runs) == 2


def test_a_failed_run_does_not_stop_polling():
    delays, runs = [], []

    def run_once():
        runs.append(1)
        if len(runs) == 1:
            raise ConnectionError("Sleeper down")

    with pytest.raises(StopLoop):
        asyncio.run(poll_forever(run_once, 600, sleep=fake_sleep(delays, 3)))
    assert len(runs) == 2


def meta(age):
    return SnapshotMeta(updated_at=NOW - age, season=2026, week=9, players=920)


@pytest.mark.parametrize(
    "snapshot, expected",
    [
        (None, 0),                              # never polled: poll now
        (meta(timedelta(hours=1)), DAY - 3600),  # restarted an hour after a poll: wait the rest
        (meta(timedelta(days=2)), 0),           # overdue: poll now
    ],
)
def test_initial_delay_waits_out_the_rest_of_the_interval(snapshot, expected):
    assert initial_delay(snapshot, DAY, NOW) == expected
