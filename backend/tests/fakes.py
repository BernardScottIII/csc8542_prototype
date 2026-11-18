"""Shared test doubles."""

import json
from pathlib import Path

import httpx

FIXTURES = Path(__file__).parent / "fixtures"

# sleeper_rosters.json -- real league's rosters with personal IDs replaced (see jq command)
# roster 1 -- owned by user
# roster 2 -- co-owned by user
# roster 3 -- owned by another user
# roster 4 -- no owner

ROSTERS = json.loads((FIXTURES / "sleeper_rosters.json").read_text())
USER_SLEEPER_ID = "730000000000000001"
LEAGUE_IDS = ["1180000000000000001", "1180000000000000002"]
OWNED_PLAYER_IDS = set(ROSTERS[0]["players"]) | set(ROSTERS[1]["players"])


def sleeper_client(routes, requests=None):
    """httpx.Client answering Sleeper URL paths from `routes`. Unknown paths get 404."""

    def handler(request):
        if requests is not None:
            requests.append(request)
        if request.url.path not in routes:
            return httpx.Response(404)
        # json.dumps so a None route returns `null` like Sleeper
        return httpx.Response(200, content=json.dumps(routes[request.url.path]), headers={"content-type": "application/json"})

    return httpx.Client(transport=httpx.MockTransport(handler))


def league_routes(username="ally_ff", season=2026, league_ids=LEAGUE_IDS[:1]):
    """Sleeper responses for a user whose leagues all have the rosters in sleeper_rosters.json."""
    routes = {
        f"/v1/user/{username}": {"username": username, "user_id": USER_SLEEPER_ID, "display_name": "Ally"},
        f"/v1/user/{USER_SLEEPER_ID}/leagues/nfl/{season}": [
            {"league_id": league_id, "season": str(season), "sport": "nfl"} for league_id in league_ids
        ],
    }
    for league_id in league_ids:
        routes[f"/v1/league/{league_id}/rosters"] = ROSTERS
    return routes
    