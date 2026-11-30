# Setup guide

Two ways to run AI QA Studio: Docker Compose (closest to production) or the local development stack (fastest to iterate).

## 1. Docker Compose

```bash
cp .env.example .env
# Edit .env: set JWT_SECRET, e.g. python -c "import secrets; print(secrets.token_urlsafe(48))"
docker compose up --build
```

This starts PostgreSQL (pgvector image), runs migrations once (`migrate` service), then the API, the worker and the web app.

| Service | URL |
| --- | --- |
| Web | http://localhost:3000 |
| API | http://localhost:8000 |
| API docs (OpenAPI) | http://localhost:8000/api/docs |

Uploads are stored in the `uploads` volume, the database in `pgdata`. To seed a demo user:

```bash
docker compose run --rm api python scripts/seed.py
```

If the browser reaches the API on another host or port, set `PUBLIC_API_URL` and `CORS_ORIGINS` in `.env` and rebuild the `web` image (the API URL is baked into the frontend build). Behind HTTPS set `COOKIE_SECURE=true`.

## 2. Local development

### Prerequisites

- Python 3.12 or newer and [uv](https://docs.astral.sh/uv/) (`pip install uv` works; then use `python -m uv` if `uv` is not on PATH)
- Node.js 22 or newer
- PostgreSQL 16+ server binaries (`initdb`, `pg_ctl`, `psql`). On Windows the EDB installer puts them in `C:\Program Files\PostgreSQL\<version>\bin`, which `devdb.py` finds automatically. Elsewhere set `PG_BIN`.

### Database

`backend/scripts/devdb.py` runs a private PostgreSQL cluster in `backend/.devdb` on `127.0.0.1:5434` with local trust authentication. It never touches a system PostgreSQL service and needs no password.

```bash
cd backend
python scripts/devdb.py start     # first run initialises the cluster and creates ai_qa_studio + ai_qa_studio_test
python scripts/devdb.py status
python scripts/devdb.py stop
```

**pgvector (required from Phase 2).** Semantic search needs the `vector` extension. Docker and CI images include it. Locally, if your PostgreSQL lacks it and you cannot install into it (Program Files needs admin rights on Windows), run the dev database from a private copy of the binaries instead:

```bash
python scripts/devdb.py stop
python scripts/devdb.py make-private                    # copies bin/lib/share into backend/.pgsql (~150 MB, gitignored)
# build pgvector (Windows: Visual Studio Build Tools; see the notes at the top of devdb.py), then:
python scripts/devdb.py install-pgvector path/to/pgvector
python scripts/devdb.py start                           # warns if pgvector is still missing
```

On Linux/macOS install your distribution's pgvector package (for example `postgresql-16-pgvector`, or `brew install pgvector`).

To use your own PostgreSQL instead, create two databases and point `DATABASE_URL` and `TEST_DATABASE_URL` at them in `backend/.env`:

```
DATABASE_URL=postgresql+psycopg://user:password@localhost:5432/ai_qa_studio
TEST_DATABASE_URL=postgresql+psycopg://user:password@localhost:5432/ai_qa_studio_test
```

### Backend

```bash
cd backend
cp .env.example .env
uv sync                                   # creates .venv from uv.lock
uv run alembic upgrade head
uv run python scripts/seed.py             # optional; prints a generated password once
uv run uvicorn app.main:app --reload --port 8000
```

In a second terminal start the worker, which processes uploads:

```bash
cd backend
uv run python -m app.worker
```

Without the worker, uploads stay "Queued". Several workers can run at once. The first indexed upload downloads the embedding model (about 130 MB) to `EMBEDDING_CACHE_DIR` or the system temp folder.

### AI and OCR (optional)

- **Language model in the UI (recommended).** Make yourself a super admin on the server, once:
  `uv run python scripts/superadmin.py you@example.com` (`--revoke` to undo, `--list` to see who is one). Then
  **Settings › AI model**: pick Claude, OpenAI (or any OpenAI-compatible server by URL) or Ollama, enter the model and
  key, **Save** and **Test connection**. It applies at once to the API and worker, overrides `backend/.env`, and the key
  is stored encrypted (needs `ENCRYPTION_KEY`) and never shown again. For Claude you can instead choose **Anthropic
  account signed in on the server**: run `ant auth login` on the machine that runs the API and worker (`--no-browser`
  over SSH). That is an Anthropic Console account billed to its organization; Claude.ai Pro/Max chat subscriptions
  cannot be used by other apps. **Use server environment** removes the UI setting.
- **Each user's own Claude key.** Any user can open **Settings › My Claude key**, click **Get my key** (their
  Anthropic account page), create a key and paste it. AI tasks that user starts then run on their key and bill to their
  own Anthropic account; it takes priority over the shared model. Keys are encrypted, never shown again, and visible to
  nobody else. Claude.ai Pro/Max subscriptions cannot be used by other apps, so this is a key, not a sign-in.
- **Claude Pro/Max, no API key (connector).** Any user can open **Settings › Connect Claude** and copy the setup
  for Claude Desktop (paste into Settings › Developer › Edit Config, restart; needs Node.js for `npx mcp-remote`) or
  Claude Code (one `claude mcp add` command). Their own Claude app, on their own plan, then reads their projects and
  saves test cases here as drafts through the MCP endpoint `POST /api/v1/mcp`. Claude acts as that user with their
  project roles; **Disconnect** revokes it. The AI buttons inside AI QA Studio still need a key (shared or personal).
  Claude.ai on the web can use the connector only when the API is reachable from the internet.
- **Language model in the environment.** Without a UI setting, set `LLM_PROVIDER` in `backend/.env` and restart the API and worker:
  - Claude: `LLM_PROVIDER=anthropic` and `ANTHROPIC_API_KEY=...` (or leave the key empty and sign in with `ant auth login`). Default model `claude-opus-5-5`, effort `high`.
  - OpenAI: `LLM_PROVIDER=openai`, `OPENAI_API_KEY`, `OPENAI_MODEL`.
  - Ollama (free, local): `LLM_PROVIDER=ollama`, `OLLAMA_MODEL` (and `OLLAMA_BASE_URL` if not the default).
  Everything else (upload, indexing, search, manual requirements) works without a model.
- **OCR.** Install Tesseract to read scanned PDF pages and images: `winget install UB-Mannheim.TesseractOCR` (admin), `apt install tesseract-ocr`, or `brew install tesseract`. It is detected automatically; set `TESSERACT_CMD` if it is not on PATH. Then use **Reprocess** on documents uploaded earlier.
- **AI evals** (spend real tokens): `LLM_PROVIDER=anthropic uv run python scripts/run_evals.py`.

### Automation sandbox (optional)

Scripts written by the AI (or by people) never run on the API or worker host. They run in a throwaway container
built from `automation/playwright`.

1. Install Podman (or Docker) on the machine that runs the worker. On Windows: `winget install RedHat.Podman`,
   then `podman machine init` and `podman machine start` (no admin rights needed once installed).
2. Build the runner image from the repository root:
   `podman build -t aiqa-playwright-runner:1.65.1 automation/playwright` (or `docker build ...`).
3. In `backend/.env` set `SANDBOX_ENGINE=podman` (or `docker`). With Docker on Linux also set
   `SANDBOX_HOST_ALIAS=host.docker.internal`. Restart the API and worker.
4. In a project, a project admin adds an environment under **Automation › Environments** and authorizes it.

Without it, scripts can still be generated, written, reviewed and downloaded; running and exploring say they are off.

### GitHub (optional)

1. Create a fine-grained personal access token for one repository with **Contents**, **Pull requests** and
   **Workflows**: read and write.
2. In a project: **Automation › GitHub & CI**, connect the repository (`owner/name`), optionally a base branch and the
   folder suites go to (default `e2e`). The token is stored encrypted (needs `ENCRYPTION_KEY`).
3. Create a CI token there and save it in the repository as the secret `AIQA_TOKEN`. Set the repository variables
   `AIQA_URL` (the API's public URL, reachable from GitHub) and `AIQA_BASE_URL` (the site to test), optionally
   `AIQA_ALLOWED_HOSTS`, plus any `E2E_*` secrets the scripts read.
4. **Pull request** on an approved script opens a PR with the suite, the runner files and
   `.github/workflows/aiqa-<key>.yml`. The workflow runs on the PR and reports its results as a CI run.

### Frontend

```bash
cd frontend
cp .env.example .env.local
npm install
npm run dev
```

Open http://localhost:3000 and create an account.

## Environment variables

Backend (`backend/.env`, or the root `.env` for Compose):

| Variable | Default | Purpose |
| --- | --- | --- |
| `ENVIRONMENT` | `development` | `production` enforces a strong `JWT_SECRET` |
| `DATABASE_URL` | dev cluster URL | SQLAlchemy URL (`postgresql+psycopg://…`) |
| `TEST_DATABASE_URL` | dev test DB | Used by pytest; the schema is dropped on each run |
| `JWT_SECRET` | empty (dev fallback) | Signs access tokens and download links; 32+ chars in production |
| `ACCESS_TOKEN_MINUTES` | `15` | Access token lifetime |
| `REFRESH_TOKEN_DAYS` | `14` | Refresh cookie lifetime |
| `COOKIE_SECURE` | `false` | Set `true` behind HTTPS |
| `CORS_ORIGINS` | `http://localhost:3000` | Comma-separated web origins allowed to call the API |
| `STORAGE_LOCAL_DIR` | `./storage` | Where uploaded files are written |
| `MAX_UPLOAD_MB` | `25` | Per-file upload limit |
| `MAX_VIDEO_MB` | `200` | Per-file limit for screen recordings on bug reports |
| `SANDBOX_ENGINE` | `none` | `podman` or `docker` turns on script runs and the explore agent |
| `SANDBOX_IMAGE` | `aiqa-playwright-runner:1.65.1` | Runner image built from `automation/playwright` |
| `SANDBOX_TIMEOUT_SECONDS` / `SANDBOX_MEMORY` / `SANDBOX_CPUS` | `900` / `2g` / `2` | Per-run limits |
| `SANDBOX_HOST_ALIAS` | `host.containers.internal` | How a container reaches `localhost` targets (`host.docker.internal` for Docker) |
| `EXPLORE_MAX_STEPS` / `EXPLORE_APPROVAL_TIMEOUT_SECONDS` | `25` / `600` | Explore agent limits |
| `GITHUB_API_URL` | `https://api.github.com` | GitHub Enterprise users point this at their API |
| `RUNNER_DIR` | repo `automation/playwright` | Runner files pushed with suites (set to `/app/runner` in the Docker image) |
| `ENCRYPTION_KEY` | empty | Fernet key that encrypts stored Figma and GitHub tokens and environment secrets. Without it, connecting Figma is refused. Generate with `python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"`; keep it stable (changing it means reconnecting Figma) |
| `MAX_FAILED_LOGINS` / `LOCKOUT_MINUTES` | `10` / `15` | Account lockout |
| `LOGIN_RATE_LIMIT_PER_MINUTE` | `5` | Per IP and per email |
| `LLM_PROVIDER` | `none` | `anthropic`, `openai`, `ollama`, or `none` (AI off) |
| `ANTHROPIC_API_KEY` / `ANTHROPIC_MODEL` / `ANTHROPIC_EFFORT` | empty / `claude-opus-5-5` / `high` | Claude settings |
| `OPENAI_API_KEY` / `OPENAI_MODEL` | empty | OpenAI settings |
| `OLLAMA_BASE_URL` / `OLLAMA_MODEL` | `http://localhost:11434/v1` / empty | Local model settings |
| `EMBEDDING_PROVIDER` / `EMBEDDING_MODEL` | `fastembed` / `BAAI/bge-small-en-v1.5` | Local embeddings (384 dimensions; `hash` is test-only) |
| `EMBEDDING_CACHE_DIR` | system temp | Where the embedding model is stored |
| `TESSERACT_CMD` / `OCR_LANGUAGES` | auto / `eng` | OCR binary and languages |
| `CHUNK_SIZE_CHARS` / `CHUNK_OVERLAP_CHARS` | `1200` / `200` | Passage size for indexing |
| `EXTRACTION_WINDOW_CHARS` | `24000` | Source text per model call during extraction |

Frontend (`frontend/.env.local`): `NEXT_PUBLIC_API_URL` (default `http://localhost:8000`) and `NEXT_PUBLIC_MAX_UPLOAD_MB`. Never put secrets in `NEXT_PUBLIC_*` variables.

## Running tests

```bash
# Backend: needs the test database (TEST_DATABASE_URL); wipes it each run
cd backend
uv run ruff check . && uv run ruff format --check .
uv run pytest

# Frontend unit and component tests
cd frontend
npm run lint && npm run typecheck && npm test

# End to end: start the API, worker and web app first (see above), then
cd frontend
npx playwright install chromium   # first time only
npm run e2e
```

Locally Playwright reuses the servers you started. In CI (`CI=true`) it starts the API and the web app itself; the worker always has to be started separately (the CI workflow runs it as a background step), otherwise uploads stay "Queued" and the upload test fails.

## Troubleshooting

| Symptom | Fix |
| --- | --- |
| Uploads stay "Queued" | Start the worker: `uv run python -m app.worker` |
| "Cannot reach the server" in the browser | The API is not running on `NEXT_PUBLIC_API_URL`, or `CORS_ORIGINS` does not include the web origin |
| Signed out after every reload | The browser blocks the refresh cookie. Web and API must be same-site (for example both on `localhost`), and `COOKIE_SECURE=true` requires HTTPS |
| `devdb.py` cannot find `initdb` | Set `PG_BIN` to the PostgreSQL `bin` directory |
| Port 5434 already in use | Set `DEVDB_PORT` and update `DATABASE_URL` / `TEST_DATABASE_URL` |
| Migration fails with `extension "vector" is not available` | Install pgvector (see Database above) |
| "Extract with AI" is disabled | No language model is configured; set `LLM_PROVIDER` and restart API and worker |
| Documents show "No text found" | Scanned pages or images without OCR: install Tesseract, then Reprocess |
