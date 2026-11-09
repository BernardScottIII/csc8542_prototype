# dataClient.py

import os

import requests

DATA_PIPELINE_URL = os.getenv("DATA_PIPELINE_URL", "http://data-service:8000")


def get_injury_reports(player_id):
    """Fetch formatted reports for one Sleeper player ID from ingestion.

    The ingestion service owns filtering and normalization. This client expects
    its player-scoped route to be ``GET /reports/{player_id}`` and a JSON list
    response containing ``player_id`` on every report.

    The exact ingestion route is an integration contract to confirm with that
    component's developer.
    """
    response = requests.get(
        f"{DATA_PIPELINE_URL}/reports/{player_id}",
        timeout=10
    )
    response.raise_for_status()
    return response.json()


def player_lookup(player_id):
    """Future interface for asking ingestion whether a Sleeper player exists.

    Sleeper documents ``GET /players/nfl`` as a bulk player map and recommends
    refreshing it at most daily. It does not document a single-player lookup
    endpoint, so ingestion should validate against its locally maintained map.
    Implement this once ingestion exposes a player validation route.
    """
    raise NotImplementedError("Player validation endpoint is not defined yet")
