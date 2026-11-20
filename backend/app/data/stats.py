"""Recent weekly stats from nflverse CSVs, joined to Sleeper players by gsis_id."""

from __future__ import annotations

import csv
import io
import logging
from collections import defaultdict
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Protocol

import httpx

from app.data.contracts import PlayerSnapshot, WeeklyStat

log = logging.getLogger(__name__)

STATS_URL = (
    "https://github.com/nflverse/nflverse-data/releases/download/"
    "stats_player/stats_player_week_{season}.csv"
)
ID_MAP_URL = "https://raw.githubusercontent.com/dynastyprocess/data/master/files/db_playerids.csv"
_MISSING = {"", "NA"}


def _value(raw: str | None) -> str | None:
    return None if raw is None or raw in _MISSING else raw


def parse_weekly_stats(csv_text: str) -> dict[str, list[WeeklyStat]]:
    """nflverse stats_player_week CSV -> gsis_id -> that player's stats in week order."""
    by_player: dict[str, list[WeeklyStat]] = defaultdict(list)
    for row in csv.DictReader(io.StringIO(csv_text)):
        values = {field: _value(row.get(field)) for field in WeeklyStat.model_fields}
        by_player[row["player_id"]].append(WeeklyStat.model_validate(values))
    for stats in by_player.values():
        stats.sort(key=lambda s: (s.season, s.week))
    return dict(by_player)


def parse_id_map(csv_text: str, column: str = "gsis_id") -> dict[str, str]:
    """DynastyProcess db_playerids CSV -> sleeper_id -> that ID column (rows missing either are skipped)."""
    return {
        row["sleeper_id"]: row[column]
        for row in csv.DictReader(io.StringIO(csv_text))
        if _value(row["sleeper_id"]) and _value(row[column])
    }


def last_games(stats: Sequence[WeeklyStat], through_week: int, count: int = 3) -> list[WeeklyStat]:
    """The player's last `count` games up to and including through_week, oldest first.

    Byes and missed games are skipped.
    """
    return [s for s in stats if s.week <= through_week][-count:]


class StatsProvider(Protocol):
    def recent_stats(self, player: PlayerSnapshot, season: int, week: int) -> list[WeeklyStat] | None: ...

class NullStats:
    """Use when stats are disabled."""
    def recent_stats(self, player: PlayerSnapshot, season: int, week: int) -> list[WeeklyStat] | None:
        return None


@dataclass(frozen=True)
class _Loaded:
    season: int
    loaded_at: datetime
    stats: dict[str, list[WeeklyStat]]
    ids: dict[str, str]

class NflverseStats:
    """Downloads the season's stats and the ID map at most once per max_age, kept in memory."""

    def __init__(
            self,
            client: httpx.Client,
            *,
            clock: Callable[[], datetime] = lambda: datetime.now(UTC),
            max_age: timedelta = timedelta(days=1),
            timeout: float = 30.0,
    ) -> None:
        self._client = client
        self._clock = clock
        self._max_age = max_age
        self._timeout = timeout
        self._loaded: _Loaded | None = None

    def recent_stats(self, player: PlayerSnapshot, season: int, week: int) -> list[WeeklyStat] | None:
        """Last 3 games, or None when stats are unavailable. Never raises."""
        try:
            loaded = self._load(season)
        except Exception:
            log.exception("nflverse stats unavailable")
            return None
        gsis_id = player.gsis_id or loaded.ids.get(player.player_id)
        if gsis_id is None:
            return None
        return last_games(loaded.stats.get(gsis_id, []), week)

    def _load(self, season: int) -> _Loaded:
        now = self._clock()
        cached = self._loaded
        if cached is None or cached.season != season or now - cached.loaded_at >= self._max_age:
            stats = parse_weekly_stats(self._get_text(STATS_URL.format(season=season)))
            ids = parse_id_map(self._get_text(ID_MAP_URL))
            self._loaded = _Loaded(season, now, stats, ids)
        return self._loaded

    def _get_text(self, url: str) -> str:
        # GitHub release downloads answer with a redirect.
        response = self._client.get(url, timeout=self._timeout, follow_redirects=True)
        return response.raise_for_status().text
    