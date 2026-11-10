import pytest

from app.data.contracts import WeeklyStat
from app.data.stats import last_games, parse_id_map, parse_weekly_stats
from tests.fakes import FIXTURES

SAQUON, BIJAN, LAMAR = "00-0034844", "00-0038542", "00-0034796"


@pytest.fixture(scope="module")
def weekly():
    return parse_weekly_stats((FIXTURES / "stats_week_sample.csv").read_text())


def weeks(stats):
    return [s.week for s in stats]


def test_parses_typed_weekly_stats_keyed_by_gsis_id(weekly):
    assert weekly[SAQUON][5] == WeeklyStat(
        season=2026, week=8, fantasy_points_ppr=12.4, targets=1, receptions=1,
        receiving_yards=24, receiving_tds=0, rushing_yards=30, rushing_tds=1,
        passing_yards=0, passing_tds=0,
    )


def test_missing_values_become_none():
    csv_text = (
        "player_id,season,week,fantasy_points_ppr,targets,receptions,receiving_yards\n"
        "00-0034844,2026,10,NA,,3,41\n"
    )
    (stat,) = parse_weekly_stats(csv_text)[SAQUON]
    assert (stat.fantasy_points_ppr, stat.targets, stat.receptions, stat.receiving_yards) == (None, None, 3, 41)


def test_id_map_links_sleeper_ids_to_gsis_ids_and_skips_na():
    ids = parse_id_map((FIXTURES / "ids_sample.csv").read_text())
    assert ids == {"4866": SAQUON, "9509": BIJAN, "4881": LAMAR}   # 13603 has gsis_id NA


@pytest.mark.parametrize(
    "gsis_id, through_week, expected",
    [
        (SAQUON, 9, [7, 8, 9]),     # missed weeks 5-6, so the last 3 games span 7-9
        (SAQUON, 6, [2, 3, 4]),     # games after through_week are ignored
        (LAMAR, 9, [3, 4, 8]),
        (BIJAN, 1, [1]),            # fewer than 3 games so far
        (BIJAN, 0, []),
    ],
)
def test_last_games_are_the_most_recent_three_up_to_the_week(weekly, gsis_id, through_week, expected):
    assert weeks(last_games(weekly[gsis_id], through_week)) == expected