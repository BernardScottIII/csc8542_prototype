# Core: injury notifications

The core turns an injury status change into an email for every user who follows that player.
It sits at the end of the pipeline:

```mermaid
flowchart LR
    S[Sleeper API] --> D[data/<br/>poll + diff]
    D -- "XADD events:injury<br/>SET context:injury:id" --> R[(Redis)]
    R -- "XREADGROUP core" --> DI[Dispatcher]
    DI -- "POST /summary/{player_id}<br/>status + news" --> SU[summary/<br/>OpenRouter LLM]
    DI -- "RPUSH notify:queue<br/>1 job per follower" --> Q[(Redis)]
    Q -- BLPOP --> W[Worker pool<br/>1..8, autoscaled]
    W -- SMTP --> M[Mailpit]
```

| Step | File | What happens |
|---|---|---|
| 1 | `dispatcher.py` | Reads `events:injury` as consumer group `core`. Loads the `InjuryContext` that data/ stored, including its follower list. |
| 2 | `summary_client.py` | Asks summary/ for **one** summary per event, shared by every follower. If the summary service is down, it uses a fallback text so the alert still goes out. |
| 3 | `dispatcher.py` | Pushes one `NotificationJob` per follower onto `notify:queue`. |
| 4 | `workers.py` | Worker threads pop jobs and send them over SMTP. Each job is tried 3 times, then moved to `notify:dead`. |
| 5 | `workers.py` | The autoscaler sizes the pool to `ceil(queue_depth / 10)` (between 1 and 8). It scales up immediately and down one worker per second. |
| 6 | `metrics.py` | Records each email's latency from detection to SMTP hand-off, plus throughput, failures and scaling events. |

The core owns no users or follows; data/ owns them and includes them in each event.

## Run it

```bash
cd backend
docker compose up --build -d
```

- API docs: <http://localhost:8000/docs> (see the **core** section)
- Mailpit inbox: <http://localhost:8025>

## Demo (2 minutes)

1. `POST /core/simulate` with `{"followers": 3}`. This publishes an injury event in data/'s exact format.
2. Open Mailpit. Three emails arrive, one per follower.
3. `GET /core/metrics` shows latency, % within SLA and the counters.
4. `POST /core/simulate` with `{"followers": 100}`, then watch `GET /core/status`. `workers` climbs, `queue_depth` drains, and `workers` falls back to 1.

## Experiment: fixed vs autoscaling

```bash
python loadtest/run_experiment.py          # needs the stack running; ~2 min
locust -f loadtest/locustfile.py --host http://localhost:8000   # sustained load, FOLLOWERS=10
```

Results from 2026-11-11: 5 injury events per case, 100 ms simulated SMTP cost per email, Docker Desktop on Windows.

| Followers | Emails | Config | p50 (s) | p95 (s) | Within 120 s | Throughput (/s) | Peak workers | Scale-down (s) |
|---|---|---|---|---|---|---|---|---|
| 1 | 5 | fixed 1 | 0.22 | 0.33 | 100% | 11.9 | 1 | n/a |
| 1 | 5 | autoscale 1..8 | 0.22 | 0.33 | 100% | 11.9 | 1 | n/a |
| 10 | 50 | fixed 1 | 2.54 | 4.87 | 100% | 9.7 | 1 | n/a |
| 10 | 50 | autoscale 1..8 | 0.79 | 1.14 | 100% | 38.1 | 5 | 3.0 |
| 100 | 500 | fixed 1 | 26.35 | 50.00 | 100% | 9.5 | 1 | n/a |
| 100 | 500 | autoscale 1..8 | 4.24 | 7.27 | 100% | 65.1 | 8 | 5.8 |

What the results show:

- **Light load (1 user):** both configurations behave the same, and the autoscaler correctly stays at 1 worker.
- **100 users:** autoscaling cuts p95 latency by about 7x (50.0 s to 7.3 s) and raises throughput by about 7x.
- **After the spike:** the pool shrinks back to 1 worker within about 6 s.
- **The SLA:** both configurations met 95% within 120 s at this load. A fixed single worker crosses the SLA at about 12 simultaneous 100-follower events (about 1,200 emails at 9.5/s), whereas autoscaling handles about 7x that.

Raw results are in `loadtest/results/`.

## Endpoints

| Method | Path | Purpose |
|---|---|---|
| GET | `/core/status` | Dispatcher alive, worker count, queue depth, mode |
| GET | `/core/metrics` | p50/p95/max latency, % within SLA, failure rate, throughput, scaling log |
| POST | `/core/metrics/reset` | Clear metrics before a run |
| POST | `/core/workers` | `{"fixed": n}` or `{"autoscale_min": a, "autoscale_max": b}`, optional `send_delay_ms` |
| POST | `/core/simulate` | Publish a fake injury event with N followers (stands in for data/) |

## Configuration (env)

| Variable | Default | Meaning |
|---|---|---|
| `REDIS_URL` | `redis://localhost:6379/0` | Shared with data/ |
| `SMTP_HOST` / `SMTP_PORT` | `localhost` / `1025` | Mailpit (`mailpit` inside compose) |
| `SUMMARY_MODE` | `stub` | `http` POSTs the player's status and news to `SUMMARY_SERVICE_URL/summary/{player_id}` |
| `SUMMARY_SERVICE_URL` | `http://summary:8000` | summary/ service |
| `CORE_AUTOSCALE`, `CORE_MIN_WORKERS`, `CORE_MAX_WORKERS` | `true`, `1`, `8` | Worker pool |
| `CORE_JOBS_PER_WORKER` | `10` | Autoscaler target queue depth per worker |
| `CORE_MAX_ATTEMPTS` | `3` | SMTP retries before the dead-letter queue |
| `CORE_SEND_DELAY_MS` | `0` | Artificial per-email cost for load tests |
| `CORE_SLA_SECONDS` | `120` | SLA used in `/core/metrics` |
| `CORE_ENABLED` | `true` | Turn the core's background threads off |

## Tests

```bash
cd backend
pip install -e ".[dev]"
pytest tests/core -q
```
