"""Fixed vs autoscaling experiment for the core (proposal: 1, 10, 100 subscribed users).

Runs against a live stack (docker compose up) and prints a markdown table:

    python loadtest/run_experiment.py --host http://localhost:8000

For each follower count and each worker configuration it: resets metrics, sets the
pool, publishes EVENTS injury events at once, waits for every email to be handed to
SMTP, then waits for the pool to shrink back to its minimum. Results also go to
loadtest/results/<timestamp>.json.
"""

import argparse
import json
import time
from datetime import datetime
from pathlib import Path

import httpx

CONFIGS = {
    "fixed-1": {"fixed": 1},
    "autoscale-1..8": {"autoscale_min": 1, "autoscale_max": 8},
}


def wait_for(predicate, timeout_s: float, interval_s: float = 0.25):
    start = time.monotonic()
    while time.monotonic() - start < timeout_s:
        value = predicate()
        if value:
            return value, time.monotonic() - start
        time.sleep(interval_s)
    raise TimeoutError("condition not met in time")


def run_case(c: httpx.Client, followers: int, events: int, config: dict, delay_ms: int) -> dict:
    c.post("/core/workers", json={**config, "send_delay_ms": delay_ms}).raise_for_status()
    wait_for(lambda: c.get("/core/status").json()["workers"] == 1, 60)  # settle from last run
    c.post("/core/metrics/reset").raise_for_status()

    expected = followers * events
    for _ in range(events):
        c.post("/core/simulate", json={"followers": followers}).raise_for_status()

    def done():
        m = c.get("/core/metrics").json()
        settled = m["counters"].get("sent", 0) + m["counters"].get("failed", 0)
        return m if settled >= expected else None

    metrics, _ = wait_for(done, timeout_s=600)
    _, scale_down_s = wait_for(lambda: c.get("/core/status").json()["workers"] == 1, 120)
    peak = max([e["workers"] for e in metrics["scaling_events"]] or [1])
    return {
        "followers": followers, "events": events, "emails": expected,
        "config": next(k for k, v in CONFIGS.items() if v == config),
        "p50_s": metrics["latency_s"]["p50"], "p95_s": metrics["latency_s"]["p95"],
        "max_s": metrics["latency_s"]["max"], "pct_within_sla": metrics["pct_within_sla"],
        "failure_rate": metrics["failure_rate"] or 0.0,
        "throughput_per_s": metrics["throughput_per_s"],
        "peak_workers": peak, "scale_down_s": round(scale_down_s, 1),
    }


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--host", default="http://localhost:8000")
    p.add_argument("--followers", default="1,10,100")
    p.add_argument("--events", type=int, default=5, help="injury events published per case")
    p.add_argument("--send-delay-ms", type=int, default=100,
                   help="simulated SMTP cost per email so worker count matters")
    args = p.parse_args()

    rows = []
    with httpx.Client(base_url=args.host, timeout=30) as c:
        for followers in [int(x) for x in args.followers.split(",")]:
            for name, config in CONFIGS.items():
                print(f"running {followers} followers x {args.events} events, {name} ...", flush=True)
                rows.append(run_case(c, followers, args.events, config, args.send_delay_ms))
        # Leave the stack in its default mode.
        c.post("/core/workers", json={**CONFIGS["autoscale-1..8"], "send_delay_ms": 0})

    cols = ["followers", "emails", "config", "p50_s", "p95_s", "pct_within_sla",
            "throughput_per_s", "peak_workers", "scale_down_s", "failure_rate"]
    print(f"\nsend delay {args.send_delay_ms} ms/email, SLA = 95% within 120 s\n")
    print("| " + " | ".join(cols) + " |")
    print("|" + "---|" * len(cols))
    for r in rows:
        print("| " + " | ".join(str(r[k]) for k in cols) + " |")

    out = Path(__file__).parent / "results"
    out.mkdir(exist_ok=True)
    path = out / f"{datetime.now():%Y%m%d-%H%M%S}.json"
    path.write_text(json.dumps({"args": vars(args), "rows": rows}, indent=2))
    print(f"\nsaved {path}")


if __name__ == "__main__":
    main()
