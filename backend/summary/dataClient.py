# dataClient.py

import requests

DATA_PIPELINE_URL = "http://data-service:8000"


def get_injury_reports():
    """
    Retrieve formatted injury reports from the ingestion component.

    Expected response format:

    [
        {
            "player_name": "Patrick Mahomes",
            "team": "Kansas City Chiefs",
            "injury": "Ankle",
            "status": "Questionable",
            "report_date": "2026-11-05",
            "source": "Sleeper"
        }
    ]
    """

    response = requests.get(
        f"{DATA_PIPELINE_URL}/reports",
        timeout=10
    )

    response.raise_for_status()

    return response.json()


def get_player_details(player_id):
    """
    Future endpoint.

    Used when detailed player information is needed.
    """

    response = requests.get(
        f"{DATA_PIPELINE_URL}/players/{player_id}",
        timeout=10
    )

    response.raise_for_status()

    return response.json()


def get_team_injuries(team_name):
    """
    Future endpoint.

    Retrieve injury reports for a specific team.
    """

    response = requests.get(
        f"{DATA_PIPELINE_URL}/teams/{team_name}/injuries",
        timeout=10
    )

    response.raise_for_status()

    return response.json()