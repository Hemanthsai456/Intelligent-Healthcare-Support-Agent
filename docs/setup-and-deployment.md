# Setup and deployment

| Path | State on 2026-12-30 |
|---|---|
| Local setup on Windows | **Verified** from a clean copy of the project: packages, migrations, demo data, plan documents, start, sign-in, frontend build and tests |
| Local setup on Linux or macOS | Not tried. CI runs the backend and frontend tests on Linux |
| Docker images | Built and started by CI on GitHub for commit `f452cfa`, without the worker, scanner and demo data. **Never run on the development computer** |
| Deployment to a server or cloud | **None. Nothing was ever deployed** |

Use synthetic data only.

## 1. What you need

- Python 3.12
- Node.js 24.15 or newer in the 24 line (22.22.2 or newer in the 22 line, and 26, also work)
- PostgreSQL 18. On Windows the installed programs are enough: a script makes a separate private database server with them
- About 2 GB of free disk space for packages and the small model. Optional models need 600 MB (handwriting) and 464 MB (voice)

## 2. Local setup

The commands are for Windows PowerShell. On Linux or macOS use `.venv/bin/` instead of `.\.venv\Scripts\` and your own PostgreSQL server.

```powershell
git clone https://github.com/adityakollapudi/Intelligent-Healthcare-Support-Agent.git
```

### Backend

From the folder `backend`:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements.txt -r requirements-dev.txt
Copy-Item .env.example .env
```

Open `.env` and fill in two values:

| Setting | Value |
|---|---|
| `JWT_SECRET` | A long random text. `python -c "import secrets; print(secrets.token_urlsafe(48))"` makes one |
| `SEED_USER_PASSWORD` | A password of your choice with at least 12 characters. All demo accounts get it |

Database, first time only. This makes a private server in `backend/.local/pgdata` that only this computer can reach:

```powershell
.\scripts\local_postgres.ps1 init
```

On later days use `.\scripts\local_postgres.ps1 start`, and `stop` when you are done.

```powershell
.\.venv\Scripts\alembic upgrade head
.\.venv\Scripts\python -m scripts.seed_demo_data
.\.venv\Scripts\python -m scripts.ingest_knowledge_base
.\.venv\Scripts\uvicorn app.main:app --port 8000
```

`ingest_knowledge_base` downloads the embedding model the first time (about 130 MB) and prepares both the plan documents and the denial policies.
Without it, the assistant and the denial explanations find no rules.

Check it: `http://127.0.0.1:8000/api/v1/health/ready` answers `"status":"ok"`, and `http://127.0.0.1:8000/docs` shows the API.

### Frontend

In a second terminal, from the folder `frontend`:

```powershell
npm ci
Copy-Item .env.example .env.local
npm run dev
```

Open `http://localhost:5173`, with this exact name, and sign in as `priya.member@example.test` with your seed password. The other accounts are in the [README](../README.md#demo-accounts-synthetic).

### After updating the project

Run these again, because the schema and the documents may have changed:

```powershell
.\.venv\Scripts\alembic upgrade head
.\.venv\Scripts\python -m scripts.ingest_knowledge_base
```

## 3. Settings

Every setting is explained in [`backend/.env.example`](../backend/.env.example). Only these are required:

| Setting | Needed for |
|---|---|
| `DATABASE_URL` | Always. Must start with `postgresql+psycopg://` |
| `JWT_SECRET` | Always |
| `SEED_USER_PASSWORD` | Only for creating the demo accounts |
| `TEST_DATABASE_URL` | Only for the tests. The name must end in `_test`, because the tests delete everything in it |
| `ANTHROPIC_API_KEY` | Only with `LLM_PROVIDER=anthropic` |
| `S3_BUCKET` and keys | Only with `DOCUMENT_STORAGE_BACKEND=s3` |
| `VITE_API_BASE_URL` (frontend) | Always. It ends up in the browser, so never put a secret in a `VITE_` setting |

Everything else has a working default.

## 4. Optional parts

| Part | How | State |
|---|---|---|
| Reading scans and handwriting | `.\.venv\Scripts\python -m scripts.download_handwriting_model` (about 600 MB) | Works. Printed text is good, handwriting experimental |
| Reading scans with Tesseract | Install Tesseract, then set `OCR_ENGINE=tesseract` and `OCR_TESSERACT_PATH` | Adapter tested with a stand-in, never with the real program here |
| Claude | `LLM_PROVIDER=anthropic` and `ANTHROPIC_API_KEY` | Tested with simulated replies only. Questions and page texts would leave the computer, so real data needs an approval first |
| Rewording of denial explanations | `EXPLANATION_REWORDING=true` | **Leave it off.** The checks miss too many mistakes ([report](denial-assistant/phase-7-report.md)) |
| Voice | Download the speech model, see the [README](../README.md#7-installation) | Smoke-tested in English |
| Malware scan | `MALWARE_SCANNER=clamav` with a running ClamAV | Tested with a test engine, never with ClamAV |
| Separate worker | `JOB_RUNNER=worker`, then `.\.venv\Scripts\python -m app.jobs.worker` | Works |

## 5. Docker Compose

`compose.yaml` describes the database, migration, API, worker, frontend, demo data and, optionally, ClamAV. From the project folder, after copying `.env.example` to `.env` and filling it in:

```powershell
docker compose build
```

```powershell
docker compose up -d db
```

```powershell
docker compose run --rm migrate
```

```powershell
docker compose --profile demo run --rm seed
```

```powershell
docker compose up -d api worker frontend
```

The page is then at `http://localhost:8080` and the API at `http://localhost:8000`. Both can be reached from this computer only.

| Checked by CI on every push | Not checked |
|---|---|
| Both images build, the migration runs, API and frontend become healthy, an API call without sign-in is refused, the API doesn't run as root | The `seed`, `worker` and `clamav` services, Tesseract inside the image, long use |

The image reads scans with Tesseract, not with the local models that the tests used. Results on scans can therefore differ. Handwriting and voice models aren't in the image.

`backend/docker-compose.yml` is a separate, older file that starts only a database for development. It was never run here.

## 6. Before any real operation

IHSA is a prototype. At least the following would be needed first. None of it has been done.

| Topic | Needed |
|---|---|
| Approval | Privacy and security review, legal basis, independent penetration test |
| Mode | `APP_ENV=production`. It refuses weak secrets, open CORS, debug logs and the development database account, and switches off `/docs` |
| Encryption | HTTPS in front of the API and the page. IHSA itself speaks plain HTTP |
| Database | Managed PostgreSQL with backups. Run migrations with the owner account, and the API with a limited one (`python -m scripts.create_app_role`) |
| Files | A private, encrypted folder or bucket, backed up together with the database. S3 storage is untested against a real bucket |
| Frontend | `VITE_API_BASE_URL` at build time, and the API address in the content security policy of `frontend/nginx.conf`, which now names only localhost |
| Uploads | A running malware scanner |
| Sign-in | The organisation's own sign-in with multi-factor. Remove the demo accounts |
| Limits | A gateway limit. The built-in limits are counted per account in the database |
| Regular jobs | `python -m scripts.cleanup_expired` once a day; `python -m scripts.verify_audit_chain` regularly |
| Monitoring | Collect `/api/v1/metrics` and watch `/api/v1/health/ready` |

## 7. Continuous integration

`.github/workflows/ci.yml` runs on every push to `main` and on pull requests: lint, migrations up and down, all backend and frontend tests, build, dependency check, secret scan and the Docker test above.
The browser tests and the evaluations aren't part of it. The last finished run, for `f452cfa`, was successful.

## 8. Common problems

| What you see | What helps |
|---|---|
| "Invalid configuration: …" at the start | The message names the setting |
| "Database is unavailable" | Start the database: `.\scripts\local_postgres.ps1 start` |
| `relation "…" does not exist`, or "not ready" because of the schema | `alembic upgrade head` |
| The assistant finds nothing | Run `scripts.ingest_knowledge_base` |
| The page can't reach the service | Open `http://localhost:5173`, not `127.0.0.1`, or add your address to `CORS_ORIGINS` |
| Scans are reported as unreadable | Install the handwriting model, see section 4 |
| Tests are skipped | `TEST_DATABASE_URL` can't be reached |
| A file with the same name as an old one opens the old notice | The content is the same. This is intended |
