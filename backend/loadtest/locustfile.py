"""Load test for core: each Locust task publishes one injury event with N followers.

    locust -f loadtest/locustfile.py --host http://localhost:8000

Env: FOLLOWERS (default 10) = subscribed users per event (proposal: 1, 10, 100).
Before a run: POST /core/metrics/reset, and POST /core/workers to pick fixed vs autoscale.
After a run: GET /core/metrics for p50/p95 latency, % within SLA, failure rate, scaling events.
"""

import os

from locust import HttpUser, between, task

FOLLOWERS = int(os.getenv("FOLLOWERS", "10"))


class InjuryEventPublisher(HttpUser):
    wait_time = between(1, 3)

    @task
    def publish_event(self):
        self.client.post("/core/simulate", json={"followers": FOLLOWERS}, name="/core/simulate")
