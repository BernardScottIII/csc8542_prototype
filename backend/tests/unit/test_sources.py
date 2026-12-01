import json
from pathlib import Path

import httpx
import pytest

from app.data.sources import FileSource, NflState, SleeperApiSource

SLICE = Path(__file__).parents[1] / "fixtures" / "players_slice.json"

# Shape of GET https://api.sleeper.app/v1/state/nfl, captured 2026-11-09.
STATE_RESPONSE = {
    "week": 9,
    "leg": 9,
    "season": "2026",
    "season_type": "regular",
    "league_season": "2026",
    "previous_season": "2025",
    "season_start_date": "2026-09-09",
    "display_week": 9,
    "league_create_season": "2026",
    "season_has_scores": True,
}


def make_source(responses, sleeps=None, **kwargs):
    """SleeperApiSource whose HTTP calls are answered from `responses` in order.

    Each item is an httpx.Response or an exception to raise. Requests are recorded.
    """
    requests = []
    replies = iter(responses)

    def handler(request):
        requests.append(request)
        reply = next(replies)
        if isinstance(reply, Exception):
            raise reply
        return reply

    client = httpx.Client(transport=httpx.MockTransport(handler))
    sleep = sleeps.append if sleeps is not None else (lambda seconds: None)
    return SleeperApiSource(client, sleep=sleep, **kwargs), requests


def test_file_source_reads_saved_players_json():
    players = FileSource(str(SLICE)).fetch_players()
    assert len(players) == 10
    assert players["4866"]["full_name"] == "Saquon Barkley"


def test_fetch_players_gets_players_url_with_timeout():
    raw = json.loads(SLICE.read_text())
    source, requests = make_source([httpx.Response(200, json=raw)], timeout=12.5)
    assert source.fetch_players() == raw
    (request,) = requests
    assert request.method == "GET"
    assert request.url == "https://api.sleeper.app/v1/players/nfl"
    assert request.extensions["timeout"] == httpx.Timeout(12.5).as_dict()


def test_fetch_state_parses_season_and_week_as_ints():
    source, requests = make_source([httpx.Response(200, json=STATE_RESPONSE)])
    assert source.fetch_state() == NflState(season=2026, week=9)
    assert requests[0].url == "https://api.sleeper.app/v1/state/nfl"


def test_retries_5xx_with_backoff_then_succeeds():
    sleeps = []
    source, requests = make_source(
        [httpx.Response(503), httpx.Response(502), httpx.Response(200, json=STATE_RESPONSE)],
        sleeps=sleeps,
    )
    assert source.fetch_state() == NflState(season=2026, week=9)
    assert len(requests) == 3
    assert sleeps == [1.0, 2.0]


def test_gives_up_after_max_attempts_on_5xx():
    source, requests = make_source([httpx.Response(500)] * 3, max_attempts=3)
    with pytest.raises(httpx.HTTPStatusError):
        source.fetch_state()
    assert len(requests) == 3


def test_does_not_retry_4xx():
    sleeps = []
    source, requests = make_source([httpx.Response(404)], sleeps=sleeps)
    with pytest.raises(httpx.HTTPStatusError):
        source.fetch_state()
    assert len(requests) == 1
    assert sleeps == []


def test_retries_transport_errors():
    source, requests = make_source(
        [httpx.ConnectTimeout("timed out"), httpx.Response(200, json=STATE_RESPONSE)]
    )
    assert source.fetch_state() == NflState(season=2026, week=9)
    assert len(requests) == 2