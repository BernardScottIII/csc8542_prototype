"""Time real LLM summaries from the summary service (the load test's events carry no articles).

Run from backend/ with the summary container up:

    python -m loadtest.time_summary --calls 10

Sends core's real request body (status from tests/fixtures/sample_context.json, plus the
player's live ESPN news when available) to POST /summary/{player_id} and reports latency.
Results also go to loadtest/results/summary-timing-<timestamp>.json.
"""

import argparse
import json
import math
import statistics
import time
from datetime import datetime
from pathlib import Path

import httpx

from app.core.contracts import InjuryContext
from app.core.summary_client import summary_request
from app.data.news import EspnNews

FIXTURE = Path(__file__).parents[1] / "tests" / "fixtures" / "sample_context.json"
PLAYER_ID = "4866"  # the fixture's player; its status goes in every request


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--url", default="http://localhost:8001")
    p.add_argument("--calls", type=int, default=10)
    p.add_argument("--pause", type=float, default=4.0,
                   help="seconds between calls, to stay under free-model rate limits")
    args = p.parse_args()

    body = summary_request(InjuryContext.model_validate_json(FIXTURE.read_text()))
    with httpx.Client() as web:
        live = EspnNews(web).recent_news(PLAYER_ID)
    if live:
        body["articles"] = [a.model_dump(mode="json") for a in live]
    source = "live ESPN" if live else "fixture"
    print(f"{len(body['articles'])} articles ({source}), {args.calls} calls to {args.url}", flush=True)

    rows = []
    with httpx.Client(base_url=args.url, timeout=60) as c:
        for i in range(args.calls):
            start = time.perf_counter()
            try:
                status = c.post(f"/summary/{PLAYER_ID}", json=body).status_code
            except httpx.HTTPError as exc:
                status = type(exc).__name__
            rows.append({"call": i + 1, "status": status, "seconds": round(time.perf_counter() - start, 3)})
            print(rows[-1], flush=True)
            if i + 1 < args.calls:
                time.sleep(args.pause)

    ok = sorted(r["seconds"] for r in rows if r["status"] == 200)
    stats = {
        "calls": len(rows),
        "ok": len(ok),
        "articles": len(body["articles"]),
        "article_source": source,
        "mean_s": round(statistics.mean(ok), 3) if ok else None,
        "p50_s": round(statistics.median(ok), 3) if ok else None,
        "p95_s": ok[max(0, math.ceil(0.95 * len(ok)) - 1)] if ok else None,
        "max_s": ok[-1] if ok else None,
    }
    print("\n" + json.dumps(stats, indent=2))

    out = Path(__file__).parent / "results"
    out.mkdir(exist_ok=True)
    path = out / f"summary-timing-{datetime.now():%Y%m%d-%H%M%S}.json"
    path.write_text(json.dumps({"args": vars(args), "summary": stats, "rows": rows}, indent=2))
    print(f"saved {path}")


if __name__ == "__main__":
    main()
