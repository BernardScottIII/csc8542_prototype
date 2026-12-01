# Fantasy Football Manager: Injury Alert Prototype

CSC 8542 (Villanova, Fall 2026), Group 1: Ally Atkins, George Mzhavanadze, Bernard Scott.

When a player you follow changes injury status on Sleeper, the prototype gathers the player's status, recent stats and news. It then asks an LLM (via OpenRouter) for a one-paragraph summary and emails every follower.

```
Sleeper --poll--> data --Redis Stream--> core --POST--> summary (OpenRouter)
                                          '--queue--> SMTP workers (1-8, autoscaled) --> Mailpit
```

| Folder | Contents |
|---|---|
| `backend/app/data/` | Sleeper ingestion, change detection, nflverse stats, ESPN news, users and follows (SQLite) |
| `backend/app/core/` | Orchestrator: reads events, requests the summary, queues and sends emails, metrics ([README](backend/app/core/README.md)) |
| `backend/summary/` | Summary service: FastAPI + OpenRouter ([README](backend/summary/README.md)) |
| `backend/tests/` | Unit and integration tests (pytest) |
| `backend/loadtest/` | Fixed vs autoscaling experiment, Locust file, LLM timing, raw results |
| `docs/` | Screenshots and recorded results |

## Requirements
- Git
- Docker Desktop (Docker Engine + Compose v2)
- Python 3.12
- An OpenRouter API key (a free account works). Without one, emails still arrive, marked "AI summary unavailable".

## Setup (once)
```bash
python3.12 -m venv .venv && source .venv/bin/activate
(cd backend && pip install ".[dev]")
cp .env.example .env
```
In `.env`, set `SUMMARY_MODE=http`, and add `OPENROUTER_API_KEY=<your key>` and `OPENROUTER_MODEL=nvidia/nemotron-3.5-lightning:free`.

## Run the demo (about 5 minutes, two terminals in `backend/`)
1. Start Redis, Mailpit and the summary service, then seed 3 users who follow 6 players:
   ```bash
   docker compose down && docker compose --env-file ../.env up -d --build redis mailpit summary
   python -m app.data.seed --users 3 --follow 9509,4866,5892,4881,4943,2216
   ```
2. Terminal 2: start the API on the recorded "before" snapshot.
   ```bash
   SLEEPER_SOURCE=file:tests/fixtures/players_before.json POLL_INTERVAL_SECONDS=0 uvicorn app.main:app
   ```
   Terminal 1: `curl -s -X POST localhost:8000/data/refresh` records the baseline.
3. Terminal 2: stop the API with Ctrl+C and restart it with `players_after.json`. Terminal 1: run the same `curl` again. You get 5 injury events.
4. Open Mailpit at http://localhost:8025 to see 15 emails with AI summaries. Metrics are at http://localhost:8000/core/metrics, and the API docs at http://localhost:8000/docs.
5. Stop: Ctrl+C in terminal 2, then `docker compose down`.

## Tests
```bash
cd backend && pytest -q
```

## Load experiment
```bash
cd backend
SUMMARY_MODE=stub docker compose --env-file ../.env up -d --build
python loadtest/run_experiment.py
```
See `backend/app/core/README.md` for the results and what they mean.