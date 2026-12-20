# ToDo AI

AI assistant for the todo app. It answers questions about a user's tasks with **RAG**: tasks are
indexed in **Qdrant** from [todo-api](https://github.com/Domiff/todo-api) events, the relevant ones
are found by meaning for each question, and an LLM (via **OpenRouter**) answers using only them.

## Stack

- **Python 3.14** + [uv](https://github.com/astral-sh/uv)
- [FastAPI](https://fastapi.tiangolo.com/) — HTTP API
- [Qdrant](https://qdrant.tech/) + `qdrant-client[fastembed]` — vector search; embeddings are computed
  locally with [FastEmbed](https://qdrant.github.io/fastembed/)
- **RabbitMQ** + [aio-pika](https://aio-pika.readthedocs.io/) — task events from todo-api
  ([CloudEvents](https://cloudevents.io/) JSON, parsed with pydantic)
- [httpx](https://www.python-httpx.org/) — LLM (OpenRouter) and `POST {AUTH_URL}/auth/verify` in todo-auth
- [authx](https://github.com/GrantVortex/authx) — read the Bearer access token from the request
- [SQLAlchemy](https://www.sqlalchemy.org/) 2 async + [Alembic](https://alembic.sqlalchemy.org/) +
  [asyncpg](https://magicstack.github.io/asyncpg/) — one chat per user in PostgreSQL
- [sqladmin](https://aminalaee.dev/sqladmin/) — admin panel at `/ai/admin` for todo-auth superusers

RabbitMQ, Qdrant, PostgreSQL and logging (Grafana / Loki) are not part of this repository: they run
in the separate **todo-infrastructure** stack.

## How it works

```
todo-api ──event──► RabbitMQ (todo.tasks) ──► todo-ai.tasks ──► consumer ──► Qdrant
                                                                              │
POST /ai/chat ──► load this user's chat (create on first message)             │
                     │                                                        │
                     ▼                                                        │
              history + search the user's tasks by meaning ◄──────────────────┘
                     │ found tasks
                     ▼
              system prompt + tasks + history + question ──► LLM ──► answer
                     │
                     ▼
              save question/answer in PostgreSQL
```

- **Indexing.** Every task change in todo-api publishes an event with the full task. todo-ai reads
  its own queue `todo-ai.tasks`: `created` / `updated` → index the task, `deleted` → remove it.
  One task is one Qdrant point with `id = task_id`.
- **Embedding.** The vector is built from the task text: title, body and category. If only other
  fields change (status, priority, deadline), the embedding is not recomputed — only the payload
  is updated.
- **Search.** A question is embedded with the same model and searched among the **asking user's**
  tasks only (filter by `user_id`). Up to `RAG_TOP_K` tasks go into the prompt.
- **Answer.** The LLM gets a system prompt with the found tasks and is told to answer only from them.
  Prior Q/A from this user's chat is included as history. The new turn is saved in PostgreSQL.
  One user has one chat: it is created on the first `POST /ai/chat` and reused after that.

## Getting started

### Environment variables

Copy `.env_template` to `.env` in the project root (it is gitignored):

```bash
cp .env_template .env
```

The variables:

```env
IS_DEBUG=true            # false in production; /docs and OpenAPI only when true
ADMIN_SECRET_KEY=        # signs the admin session cookie

CORS_ORIGINS=["http://localhost:5173","http://127.0.0.1:5173"]

# Auth (todo-auth JWT RS256; copy keys/jwt-public.pem from todo-auth)
AUTH_URL=http://127.0.0.1:8010   # http://todo-auth:8010 in Docker on todo-network

# LLM (OpenRouter)
API_KEY=                 # OpenRouter API key
AI_URL=https://openrouter.ai/api/v1
MODEL=                   # e.g. a free model, see https://openrouter.ai/models?max_price=0

# HTTP client proxy (optional)
PROXY=                   # e.g. http://127.0.0.1:10809; empty — no proxy
PROXY_HOSTS=["all://openrouter.ai"]   # httpx mount patterns that go through PROXY

# RabbitMQ (same credentials as in todo-infrastructure's .env)
RABBITMQ_USER=
RABBITMQ_PASSWORD=
RABBITMQ_HOST=localhost  # todo-rabbitmq when running in todo-network
RABBITMQ_PORT=5672

# Qdrant
QDRANT_HOST=localhost    # todo-qdrant when running in todo-network
QDRANT_PORT=6333

# PostgreSQL
POSTGRES_DB=todo_ai
POSTGRES_USER=todo_ai
POSTGRES_PASSWORD=
POSTGRES_HOST=localhost  # todo-pg when running in todo-network
POSTGRES_PORT=5432
```

Put the auth service public key at `keys/jwt-public.pem` (same file as in todo-auth). Docker Compose
mounts `./keys` read-only into the container.

Optional RAG settings (`backend/core/settings.py`, `RagSettings`):

| Variable              | Default                        | Description                                                        |
|-----------------------|--------------------------------|--------------------------------------------------------------------|
| `RAG_COLLECTION`      | `tasks`                        | Qdrant collection name                                             |
| `RAG_EMBEDDING_MODEL` | `Qwen/Qwen3-Embedding-0.6B-Q`  | FastEmbed model; its vector size defines the collection            |
| `RAG_MODELS_DIR`      | `<project>/models`             | where the model is cached (~1.1 GB, ignored by git)                |
| `RAG_TOP_K`           | `5`                            | how many tasks go into the prompt                                  |
| `RAG_SCORE_THRESHOLD` | not set                        | minimum similarity; weaker matches are dropped                     |

> Changing `RAG_EMBEDDING_MODEL` to a model with another vector size needs a new collection
> (a different `RAG_COLLECTION`) and re-indexing: an existing collection is not recreated.

Server settings (`UvicornSettings`), all optional:

| Variable                      | Default   | Description                                                   |
|-------------------------------|-----------|---------------------------------------------------------------|
| `UVICORN_HOST`                | `0.0.0.0` | address to listen on                                          |
| `UVICORN_PORT`                | `8020`    | port (todo-api uses 8000, todo-auth 8010)                     |
| `UVICORN_PROXY_HEADERS`       | `true`    | trust `X-Forwarded-Proto` / `X-Forwarded-For` from a proxy    |
| `UVICORN_FORWARDED_ALLOW_IPS` | `*`       | which addresses may send these headers                        |
| `UVICORN_ROOT_PATH`           | empty     | path prefix, if a proxy serves the app under one              |

App settings (`AppSettings`):

| Variable    | Default | Description                                      |
|-------------|---------|--------------------------------------------------|
| `IS_DEBUG`  | `true`  | when `true`, serves `/docs` and `/openapi.json`; admin cookie over HTTP |

CORS (`CORSSettings`): credentials are allowed, so origins must be explicit (not `*`). Defaults
are the Vite ports below; override with `CORS_ORIGINS` in `.env`.

| Variable                 | Default                                              | Description        |
|--------------------------|------------------------------------------------------|--------------------|
| `CORS_ORIGINS`           | `http://localhost:5173`, `http://127.0.0.1:5173`     | allowed origins    |
| `CORS_ALLOW_CREDENTIALS` | `true`                                               | cookies / auth     |

Auth settings (`AuthSettings`):

| Variable          | Default                 | Description                                      |
|-------------------|-------------------------|--------------------------------------------------|
| `AUTH_URL`        | required                | base URL of todo-auth (no trailing slash)        |
| `JWT_PUBLIC_KEY`  | `keys/jwt-public.pem`   | path to the RS256 public key (authx)              |
| `JWT_ALGORITHM`   | `RS256`                 | must match todo-auth                             |

Admin (`AdminSettings`):

| Variable            | Default      | Description                                      |
|---------------------|--------------|--------------------------------------------------|
| `ADMIN_SECRET_KEY`  | required     | signs the admin session cookie                   |
| `ADMIN_BASE_URL`    | `/ai/admin`  | path behind Caddy (`/ai/*` → todo-ai)            |

### Infrastructure

todo-ai needs, from todo-infrastructure:

- **RabbitMQ** with the queue `todo-ai.tasks` bound to the `todo.tasks` exchange by `tasks.#`
  (declared in `rabbitmq/definitions.json`, imported by the `rabbitmq-init` container);
- **Qdrant** (`qdrant/qdrant`, port 6333);
- **PostgreSQL** with a service database `todo_ai` (create the role and database like `todo_api` /
  `todo_auth` in todo-infrastructure). Then apply Alembic:

  ```bash
  uv run alembic upgrade head
  ```

  From the host set `POSTGRES_HOST=127.0.0.1` (or `localhost`); in Docker use `todo-pg`.

The Qdrant collection and its payload indexes (`user_id`, `completed`) are created on startup.

### Run

```bash
uv sync
uv run python -m backend.main
```

Or with auto-reload for development:

```bash
uv run fastapi dev --port 8020
```

`python -m backend.main` starts Uvicorn with the settings above; the app itself is
`backend.main:app` (`[tool.fastapi]` in `pyproject.toml`). On startup it connects to
RabbitMQ and Qdrant, creates the collection if needed and starts the queue consumer; if RabbitMQ or
Qdrant is not reachable, startup fails.

The first indexing or search downloads the embedding model from Hugging Face (~1.1 GB) into
`RAG_MODELS_DIR`, so it takes a few minutes. Behind a proxy, set `HTTPS_PROXY` in the environment:
`PROXY` from `.env` is used only by the HTTP client for the LLM.

## Tests

pytest (pytest-asyncio, Faker) hits `POST`/`GET /ai/chat` through httpx. The LLM call is replaced
with an in-memory fake (**no OpenRouter**). Qdrant runs in-process (`AsyncQdrantClient(":memory:")`)
with the real store and FastEmbed, so index/search/filter by `user_id` are exercised without a
Qdrant server or RabbitMQ. Auth is overridden: tests do not call `POST /auth/verify`.

Chat tests use Postgres from `.env` and delete created chats afterwards. The embedding model is
read from `RAG_MODELS_DIR` (already cached after a local run).

```bash
uv sync
uv run pytest tests
```

Needs `keys/jwt-public.pem` (imported with the app) and, for chat tests, migrations applied and
Postgres at `POSTGRES_HOST`. From the host do not edit `.env`; override the host in the command if
it still points at a Docker hostname (`todo-pg`, `pg`):

```bash
POSTGRES_HOST=127.0.0.1 uv run pytest tests
```

Coverage: `/ai/chat` (answer, RAG context, history, isolation by user, 401/422), task text and
prompt context, index vs payload update when the text is unchanged, delete, and
created/updated/deleted/unknown events.

## Docker Compose

1. Start todo-infrastructure (RabbitMQ with the `todo-ai.tasks` queue and Qdrant).

2. Set the Docker hosts in `.env`: `RABBITMQ_HOST=todo-rabbitmq`, `QDRANT_HOST=todo-qdrant`,
   `POSTGRES_HOST=todo-pg` (as in `.env_template`).

3. Build and start the service:
   ```bash
   docker compose up -d --build
   ```

| Service      | Container | Port                          | Notes                                                          |
|--------------|-----------|-------------------------------|----------------------------------------------------------------|
| AI (Uvicorn) | `todo-ai` | `8020:8020`                   | Also `todo-ai:8020` from other services in `todo-network`      |

From the browser, **todo-infrastructure** Caddy proxies `/ai/*` to `todo-ai:8020` on the same
`SITE_ADDRESS` as todo-api and todo-auth. Direct access is `http://localhost:8020`. Clients must
send a valid **Bearer** access token (see [API](#api)).

Mount `./keys` with `jwt-public.pem` and set `AUTH_URL=http://todo-auth:8010` so verify works on
`todo-network`.

The embedding model is not in the image: `./models` is mounted to `/app/models`
(`RAG_MODELS_DIR`). If the folder is empty, the model is downloaded there on the first indexing or
search and kept between restarts.

Proxy in Docker:

- `PROXY` must be reachable from the container. `127.0.0.1` or `0.0.0.0` there is the container
  itself, so point it to the host, e.g. `x` with
  `extra_hosts: ["host.docker.internal:host-gateway"]` in `docker-compose.yml`, and let the proxy
  listen on the Docker bridge, not only on `127.0.0.1`.
- Write values in `.env` without quotes when you start the image with `docker run --env-file`: it
  keeps the quotes, and `PROXY="http://..."` fails with `Unknown scheme for proxy URL`.
  `docker compose` strips them.
- The model download goes through `HTTPS_PROXY`, not `PROXY`; add it to `environment:` if Hugging
  Face is reachable only through the proxy.

## API

Both routes require the todo-auth **access token** in the `Authorization` header. The service reads
the token with authx, calls `POST {AUTH_URL}/auth/verify`, and uses the returned user `id` for RAG
search and to load that user's single chat. Invalid or missing tokens return `401`. There is no
`user_id` or `chat_id` in the request: the chat is looked up by the authenticated user and created
on the first `POST /ai/chat`.

### `POST /ai/chat`

Ask a question. History from this user's chat is sent to the LLM; the new turn is stored.

#### Request

Header: `Authorization: Bearer <access_token>`

Body:

```json
{"question": "Do I have tasks about the report?"}
```

#### Response

```json
{"answer": "Yes, task 12: Prepare the weekly report."}
```

LLM failures are `500`.

### `GET /ai/chat`

Same Bearer token. Returns this user's messages. If the user has not asked yet, the list is empty
(`[]`); the chat is not created until the first `POST /ai/chat`.

```json
[
  {
    "id": 1,
    "user_id": 3,
    "chat_id": 1,
    "question": "Do I have tasks about the report?",
    "answer": "Yes, task 12: Prepare the weekly report.",
    "created_at": "2026-12-19T14:00:00+00:00"
  }
]
```

Interactive docs: `/docs` (only when `IS_DEBUG=true`).

## Admin panel

`/ai/admin` (through Caddy: the same `SITE_ADDRESS` as `/ai/*`; locally also
`http://localhost:8020/ai/admin`). Only **active superusers** from todo-auth can log in: the form
posts email and password to `{AUTH_URL}/auth/login`, then checks `/auth/verify`. Promote a user in
todo-auth (admin or SQL):

```sql
UPDATE users SET is_superuser = true WHERE email = 'admin@example.com';
```

Views are grouped in the sidebar:

| Category      | View     | What you can do |
|---------------|----------|-----------------|
| **Assistant** | Chats    | One row per user (`user_id` unique) |
| **Assistant** | Messages | Questions and answers in those chats |

## Project structure

```
backend/
├── main.py                 # app = create_app(); python -m backend.main runs Uvicorn
├── core/
│   ├── settings.py         # pydantic-settings: app, rabbitmq, http, ai, db, cors, admin, qdrant, rag, uvicorn, auth
│   ├── setup.py            # create_app(), lifespan, CORS, sqladmin
│   ├── depends.py          # SessionDep, CurrentUserIdDep: Bearer token + /auth/verify
│   ├── security.py         # AuthX (JWT from headers)
│   ├── http.py             # shared httpx client (timeouts, limits, proxy per host)
│   └── logging.py          # JSON logging
├── infrastructures/
│   ├── rabbitmq.py         # connection, Event[DataT] envelope, consume() / consumer()
│   ├── qdrant.py           # AsyncQdrantClient connection
│   └── postgresql.py       # engine, session_maker, Base, get_session
├── rag/
│   ├── schemas.py          # TaskEventTypes, TaskData (event payload), SearchResult
│   ├── stores.py           # QdrantStore: collection, upsert, payload, delete, search
│   ├── services.py         # QdrantService: index_task, delete_task, search_tasks
│   └── handlers.py         # handle_task_event: dispatch by event type
├── assistant/
│   ├── models.py           # Chat, Message
│   ├── schemas.py          # QuestionSchema, AnswerSchema, MessageSchema
│   ├── repositories.py     # ChatRepository, MessageRepository
│   ├── services.py         # AssistantService: RAG + chat history + persist
│   ├── admin.py            # ChatAdmin, MessageAdmin
│   ├── depends.py          # AssistantServiceDep
│   └── router.py           # POST /ai/chat, GET /ai/chat
└── admin/                  # sqladmin setup and admin login backend
keys/                       # jwt-public.pem from todo-auth (gitignored, mounted in Docker)
models/                     # embedding model cache (gitignored, mounted in Docker)
templates/sqladmin/         # sqladmin template overrides (email login form)
Dockerfile
docker-compose.yml          # ai service only; infrastructure is in todo-infrastructure
alembic.ini
migrations/
tests/                      # pytest: /ai/chat, RAG index/events (LLM and Qdrant faked)
.env_template
```

## Events (RabbitMQ)

```
todo-api ──► todo.tasks (topic) ──tasks.#──► todo-ai.tasks ──► todo-ai
```

| Event type             | Action                          |
|------------------------|---------------------------------|
| `todo.task.created.v1` | index the task                  |
| `todo.task.updated.v1` | re-index the task               |
| `todo.task.deleted.v1` | remove the task from the index  |

The payload matches todo-api's `TaskData`; extra fields (e.g. `tg_id`, `changed_via`) are ignored.
Indexing uses `task_id`, `user_id`, `title`, `body`, `completed`, `deadline`, `priority`,
`category`. An unknown event type is rejected.

If a message fails, it is logged as `Failed to handle message` and rejected without requeue;
RabbitMQ moves it to `todo-ai.tasks.dlq` (see todo-infrastructure `definitions.json`). If the
consumer itself stops (for example, the queue does not exist), it is logged as `Consumer stopped`.

Only changes made after todo-ai started are indexed; tasks created earlier have to be indexed once
separately.

## Logging

JSON lines to stdout:

| Message                     | Fields                                    |
|-----------------------------|-------------------------------------------|
| `rag index`                 | `task_id`, `user_id`, `action` (`upsert` / `update_payload`) |
| `rag delete`                | `task_id`                                 |
| `rag search`                | `user_id`, `found`, `scores`              |
| `Failed to handle message`  | `message_id`, `routing_key`, traceback    |
| `Consumer stopped`          | `queue`, traceback                        |

The `scores` of `rag search` help to choose `RAG_SCORE_THRESHOLD` for the model.

## Limitations

- Semantic search returns at most `RAG_TOP_K` tasks, so questions like "what are all my tasks?" or
  "how many tasks do I have?" see only part of them.
- Only the task text goes into the prompt, so the LLM does not see deadlines, status or priority.
- Free OpenRouter models are often rate-limited (`429`); LLM errors are returned as `500`.
