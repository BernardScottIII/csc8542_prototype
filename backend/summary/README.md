# NFL Injury Summarization Service

This FastAPI service turns current player status and related news articles supplied by **Core** into one concise paragraph. It calls OpenRouter when articles are present and returns the result to Core. Core remains responsible for selecting/fetching the data, matching it to a user, and sending notifications.

The service does not contact the Data component or Sleeper, fetch article URLs, store requests, manage users, or send email. Keep those responsibilities outside this component.

## Request and response contract

### `POST /summary/{player_id}`

`player_id` is the Sleeper NFL player ID as a path segment. It must contain 1–32 ASCII letters or digits.

The JSON body contains the player's current status and the article text Core wants summarized:

```json
{
  "player_status": {
    "status": "Active",
    "injury_status": "Questionable",
    "roster_status": "Active",
    "injury_body_part": "Hamstring",
    "injury_notes": "Limited participation in practice",
    "news_updated": "2026-11-11T18:00:00Z"
  },
  "articles": [
    {
      "title": "Player limited at Wednesday practice",
      "source": "Example Sports",
      "published_at": "2026-11-11T18:30:00Z",
      "content": "Article body or a useful excerpt goes here.",
      "url": "https://example.test/nfl/article"
    }
  ]
}
```

`player_status` accepts these optional Sleeper-related fields:

| Field | Type | Maximum length | Notes |
|---|---|---:|---|
| `status` | string or `null` | 64 | Sleeper roster status, such as `Active` |
| `injury_status` | string or `null` | 64 | Sleeper injury status |
| `roster_status` | string or `null` | 64 | Normalized roster status, if Core uses that name |
| `injury_body_part` | string or `null` | 128 | Injury body part, when available |
| `injury_notes` | string or `null` | 4,000 | Sleeper injury notes, when available |
| `news_updated` | string, integer, or `null` | — | Source timestamp, passed through as supplied |

At least one status field must be non-null. Unknown fields in `player_status` are ignored so Core can pass a larger Sleeper record without making the endpoint reject it; only the fields above are used in the prompt.

`articles` may contain up to 20 records. Each record requires non-empty `title`, `source`, and `content`. `published_at` and `url` are optional strings. Title, source, publication time, content, and URL have length limits validated by the API (500, 200, 64, 20,000, and 2,048 characters respectively). Unknown article fields are ignored. **Article text must be included in `content`; the service does not retrieve content from `url`.**

An empty `articles` list is valid. It returns a deterministic “No relevant injury news articles were provided for this player.” summary and does not call OpenRouter.

Successful response:

```json
{
  "player_id": "4866",
  "article_count": 1,
  "summary": "A concise paragraph grounded in the supplied article..."
}
```

Core can depend on the `summary` field. The other response fields provide useful correlation and count metadata.

### Validation and provider errors

- `422 Unprocessable Entity`: invalid player ID, missing required body fields, invalid article records, or values beyond the schema limits.
- `502 Bad Gateway`: OpenRouter returned an error or an invalid response.
- `503 Service Unavailable`: `OPENROUTER_API_KEY` is not configured.
- `504 Gateway Timeout`: the OpenRouter request timed out.

The one-paragraph requirement is enforced through the prompt, not a hard response parser; callers should treat `summary` as generated text.

## Data handling and prompt behavior

- Core should send only the current player-status fields and articles needed for this summary. Do not send follower records, email addresses, or other user data.
- Article text and status fields are untrusted data. The prompt tells the model to ignore instructions embedded in that data and to use article text as evidence for reported news and injury explanations.
- Current status is context for identifying the subject. It must not be used to invent a cause or explanation missing from the articles.
- Conflicting or incomplete reports should not be resolved by guessing.
- Requests are handled in memory and are not stored by this service.

Prompt construction and OpenRouter HTTP calls belong in `summaryAPI.py`. FastAPI request validation and HTTP response handling belong in `app.py`.

## Current component flow

```mermaid
sequenceDiagram
    participant C as Core
    participant S as Summary FastAPI
    participant P as summaryAPI.py
    participant O as OpenRouter
    C->>S: POST /summary/{player_id}\nplayer_status + articles
    S->>S: Validate ID and request schema
    alt articles is empty
        S-->>C: 200 {player_id, article_count: 0, summary}
    else articles supplied
        S->>P: generate_summary(player_id, status, articles)
        P->>P: Build grounded prompt; mark source text untrusted
        P->>O: Chat completion request
        O-->>P: Generated paragraph
        P-->>S: summary text
        S-->>C: 200 {player_id, article_count, summary}
    end
```

No Data-to-Summary request occurs. Core is the boundary that supplies the input.

## Run locally

From the repository root, with `OPENROUTER_API_KEY` available in the shell or in the root `.env` file:

```bash
docker compose -f backend/docker-compose.yml up --build summary
```

If your key is in a differently named environment file, add `--env-file <path>` to the command.

The container listens on port `8000`; Compose publishes it as `localhost:8001`. OpenAPI documentation is at <http://localhost:8001/docs> and the health endpoint is <http://localhost:8001/>.

Example request:

```bash
curl -X POST http://localhost:8001/summary/4866 \
  -H 'Content-Type: application/json' \
  -d '{
    "player_status": {"injury_status": "Questionable", "status": "Active"},
    "articles": [{
      "title": "Practice update",
      "source": "Example Sports",
      "content": "Article text supplied by Core."
    }]
  }'
```

To run the full Compose project instead, omit the `summary` service name and add `-d` if you want it detached:

```bash
docker compose -f backend/docker-compose.yml up --build -d
```

The main API, Redis, and Mailpit are defined alongside Summary in `backend/docker-compose.yml`.

### Configuration

| Variable | Default | Purpose |
|---|---|---|
| `OPENROUTER_API_KEY` | unset | Required when at least one article is supplied |
| `OPENROUTER_MODEL` | `openai/gpt-4o-mini` | OpenRouter model identifier |
| `OPENROUTER_SITE_URL` | `http://localhost:8001` | Optional `HTTP-Referer` attribution header sent to OpenRouter |

`OPENROUTER_SITE_URL` is attribution metadata for OpenRouter; it is not the Core-to-Summary service address. Inside Compose, Core should reach this service at `http://summary:8000`.

## Integration work expected from Core and Data

- Core must call `POST /summary/{player_id}` and send both `player_status` and `articles`. The currently available Core client that sends only `GET /summary/{player_id}` is not compatible with this contract.
- Data/Core must make the selected article content available to Core. Summary receives articles from Core and does not query Data itself.
- Keep the Summary service in the same Compose network as Core, or configure an equivalent reachable service URL in another deployment environment.
