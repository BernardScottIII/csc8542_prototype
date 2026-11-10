"""Recent weekly stats from nflverse CSVs, joined to Sleeper players by gsis_id."""

from __future__ import annotations

import csv
import io
from collections import defaultdict
from collections.abc import Sequence

from app.data.contracts import WeeklyStat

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


def parse_id_map(csv_text: str) -> dict[str, str]:
    """DynastyProcess db_playerids CSV -> sleeper_id -> gsis_id (rows missing either are skipped)."""
    return {
        row["sleeper_id"]: row["gsis_id"]
        for row in csv.DictReader(io.StringIO(csv_text))
        if _value(row["sleeper_id"]) and _value(row["gsis_id"])
    }


def last_games(stats: Sequence[WeeklyStat], through_week: int, count: int = 3) -> list[WeeklyStat]:
    """The player's last `count` games up to and including through_week, oldest first.

    Byes and missed games are skipped.
    """
    return [s for s in stats if s.week <= through_week][-count:]