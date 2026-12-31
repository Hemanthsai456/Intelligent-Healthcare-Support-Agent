# Intelligent Healthcare Support Agent (IHSA)

**An AI-powered healthcare support platform for understanding insurance documents, explaining recorded claim denials, and assisting customers through evidence-based support workflows.**

> This is an independent educational and technical case-study project. It uses synthetic information and is not an official healthcare or insurance service. It does not make insurance coverage, approval, denial, medical necessity, or clinical decisions. All important decisions require authorized human or insurer review.

Built by **Aditya Kollapudi** and **Hemanth Sai Charagundla** (CBIT, AI & DS) as a case study associated with an Evernorth internship. It is **not** an Evernorth product and uses no Evernorth data or systems.
Don't upload real personal or health information.

| | |
|---|---|
| ![Assistant](docs/screenshots/02-member-home.png) | ![Explanation of a denial](docs/screenshots/06-explanation-english.png) |

[Overview](#1-overview) · [Features](#2-features) · [Technology](#3-technology) · [Architecture](#4-architecture) · [Roles](#5-user-roles) · [Project structure](#6-project-structure) · [Installation](#7-installation) · [Settings](#8-settings) · [API](#9-api) · [Testing](#10-testing) · [Limitations](#11-limitations) · [Documentation](#12-documentation)

## 1. Overview

**The problem.** People get a denial letter and don't know what it means, which rule it rests on, or what to do next. The answer is spread over the letter, plan documents in several versions, and claim records.
Support staff then have to collect the same facts again by hand.

**What IHSA does.** A member uploads the notice. IHSA reads it, lets them check the details, finds the plan rules that applied on that date, and explains the notice in English, Telugu or Hindi. Every statement names its source.
When something is unclear or contradictory, it says so and brings in a support agent. It also answers questions about plans and claims, and checks whether the papers for a prior authorization are complete.

**What is technically interesting**

- **Code decides, sources prove.** Rules choose the facts. Every quote, number, date and source is checked again before anything is shown. A language model is optional and can never decide or fetch anything.
- **Similar isn't evidence.** The search combines meaning, words and exact identifiers. A passage counts only if it states the matching rule, for that plan, on that date.
- **"I don't know" is a result.** Missing, unreadable, outdated and contradictory evidence each have their own state.
- **Access rules come before the search**, in the database query.
- **Weak results are reported.** For example, only 26 of 75 notices in new wording were classified exactly. All others went to a person.

## 2. Features

| Feature | State |
|---|---|
| **Denial help**: upload, reading with page numbers, correction, evidence, explanation, questions, history | Tested from start to end |
| **English, Telugu, Hindi** for denial help and the assistant | Works. The language **wasn't reviewed by a native speaker** |
| **Human review**: queue, corrections with proof, explanation by a person, conditions for closing | Tested |
| **Assistant** for claims, benefits, policies and documents, with sources and "Why this answer?" | Tested in its default mode without a language model |
| **Prior-authorization readiness**: checks each required paper, never approves | Tested |
| **Document reading**: PDF text and local OCR for scans | Tested. Handwriting is experimental |
| **Comparison** of two documents and of two policy versions | Tested |
| **Roles, ownership, audit log, limits, monitoring** | Tested by the project itself, not by an outside party |
| **Voice** questions, turned into text on the server | Smoke test in English only |
| **Claude, translation service, S3 storage, ClamAV** | Connected in code, tested **only with stand-ins** |

The full list with evidence: [release report](docs/release-report.md#2-feature-inventory).

## 3. Technology

| Layer | Used |
|---|---|
| Backend | Python 3.12, FastAPI, Pydantic 2, SQLAlchemy 2, Alembic |
| Database | PostgreSQL 18: records, vectors, full-text search, job queue, audit log. 39 tables, 16 migrations |
| Search | FastEmbed with `BAAI/bge-small-en-v1.5` on the CPU, PostgreSQL full text, Reciprocal Rank Fusion |
| Documents | PyMuPDF, RapidOCR, TrOCR for handwriting (ONNX Runtime). Tesseract in the Docker image |
| Voice | faster-whisper on the server, speech of the browser for reading aloud |
| Language model (optional) | Claude through the official `anthropic` package. Off by default |
| Security | Argon2id (argon2-cffi), signed tokens (PyJWT) |
| Frontend | React 18, TypeScript 5, Vite 6, React Router 7 |
| Tests | pytest, Vitest, Testing Library, Playwright, axe-core, ruff, ESLint |
| Delivery | Dockerfiles, Docker Compose, GitHub Actions |

## 4. Architecture

```mermaid
flowchart LR
  U[Browser: React] -->|"REST and token"| A[FastAPI]
  A --> Z[Sign-in, roles, ownership]
  Z --> C[Assistant]
  Z --> D[Denial help]
  Z --> P[Documents and readiness]
  Z --> H[Cases and human review]
  C --> S[Hybrid search]
  D --> S
  P --> J[Reading job: PDF text, OCR, rules]
  S --> B[("PostgreSQL")]
  J --> B
  H --> B
  P --> F[("Private files")]
  C -. "optional" .-> L[Claude]
```

From a denial notice to an answer:

```mermaid
flowchart LR
  N[Notice] --> R[Read details, with page] --> K[Member checks them] --> E[Find reasons and plan rules] --> X[Explain, with sources] --> Q[Questions]
  E -->|"unclear, missing, contradicting"| M[Person]
  X --> M
  Q --> M
```

Diagrams of the backend, frontend, document reading, search and human review, and what happens when a part fails: [architecture](docs/architecture.md).

## 5. User roles

| Role | Can | Can't |
|---|---|---|
| **Member** | Send a bill they paid; see own claims, benefits, documents, notices and cases; use the assistant | See anything of other members |
| **Provider** | Send claims and prior authorization requests for the clinic, look up benefits and requirements, upload own papers, check readiness, get own notices explained | Open member records or another clinic's claims: no provider–member relationship is stored |
| **Support agent** | Work on cases, correct details with proof, write explanations | Open notices of cases that aren't theirs or are closed; change an insurer's decision |
| **Administrator** | Create users, assign cases, see metrics and the audit log | Read notices, documents or conversations |

The backend checks this on every request. How each role uses the app: [user guide](docs/user-guide.md).

## 6. Project structure

```
backend/
  app/
    api/v1/       14 route modules
    agent/        supervisor and specialists of the assistant
    authz/        roles and permissions
    cases/        life of a support case
    denials/      reasons, plan rules, explanations, questions
    documents/    file checks, OCR, fields, readiness, storage, scanner
    jobs/         queue and worker
    privacy/      masking of personal details
    rag/          indexing, search, answers with sources
    services/     business rules       models/, schemas/, repositories/, core/, tools/
  data/           knowledge/ and policies/ (fictional), samples/, evaluation/
  migrations/     Alembic, 0001 to 0016
  scripts/        demo data, indexing, evaluations, checks
  tests/          unit, integration, api
frontend/
  src/            pages, features, components, services
  e2e/            browser tests
docs/             documentation and screenshots
compose.yaml      containers          .github/workflows/ci.yml   automatic checks
```

## 7. Installation

You need **Python 3.12**, **Node.js 24.15 or newer** (22.22.2+ and 26 also work) and **PostgreSQL 18**. The commands are for Windows PowerShell and were tried on a clean copy.

```powershell
git clone https://github.com/adityakollapudi/Intelligent-Healthcare-Support-Agent.git
```

**Backend**, from `backend/`:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements.txt -r requirements-dev.txt
Copy-Item .env.example .env
```

In `.env`, set `JWT_SECRET` (a long random text) and `SEED_USER_PASSWORD` (12 characters or more). Then:

```powershell
.\scripts\local_postgres.ps1 init
.\.venv\Scripts\alembic upgrade head
.\.venv\Scripts\python -m scripts.seed_demo_data
.\.venv\Scripts\python -m scripts.ingest_knowledge_base
.\.venv\Scripts\uvicorn app.main:app --port 8000
```

`init` is for the first time only. Later use `.\scripts\local_postgres.ps1 start`. The indexing downloads a model of about 130 MB once.

**Frontend**, in a second terminal, from `frontend/`:

```powershell
npm ci
Copy-Item .env.example .env.local
npm run dev
```

Open **http://localhost:5173** with exactly this name.

**Optional:** reading scans and handwriting needs one more model (about 600 MB), from `backend/`:

```powershell
.\.venv\Scripts\python -m scripts.download_handwriting_model
```

Voice (about 464 MB):

```powershell
.\.venv\Scripts\python -c "from huggingface_hub import snapshot_download; snapshot_download('Systran/faster-whisper-small', local_dir='.local/models/faster-whisper-small')"
```

Docker Compose, production settings and common problems: [setup and deployment](docs/setup-and-deployment.md). The Docker setup was tested only by CI, not on a developer's PC.

### Demo accounts (synthetic)

All use the `SEED_USER_PASSWORD` that you chose.

| Role | Email | Try this |
|---|---|---|
| Member | `priya.member@example.test` | **Denial help**: upload `backend/data/samples/denials/prior_authorization_denial.pdf`. Or ask "Why is my request still pending, and what information is missing?" |
| Member | `lee.member@example.test` | "How much will a telehealth visit cost me?" shows two sources that contradict each other |
| Provider | `jordan.provider@example.test` | Upload `pa_request_mri_complete.pdf` and `referral_letter_mri.pdf` from `backend/data/samples/documents/`, then **PA readiness** |
| Support agent | `sam.agent@example.test` | **Denial reviews** or **Case queue** |
| Administrator | `alex.admin@example.test` | **Admin dashboard**, **Operations**, **Users** |

## 8. Settings

| Setting | Required | Meaning |
|---|---|---|
| `DATABASE_URL` | Yes | PostgreSQL, starting with `postgresql+psycopg://` |
| `JWT_SECRET` | Yes | Signs the tokens. At least 32 random characters |
| `SEED_USER_PASSWORD` | For demo data | Password of the demo accounts |
| `VITE_API_BASE_URL` | Yes, frontend | Address of the API |
| `CORS_ORIGINS` | No | Allowed page addresses. Default `http://localhost:5173` |
| `OCR_ENGINE` | No | `local` (default), `tesseract`, `disabled` |
| `LLM_PROVIDER`, `ANTHROPIC_API_KEY` | No | `extractive` (default, no language model) or `anthropic`. **With Claude, questions and document text leave the computer** |
| `DOCUMENT_STORAGE_BACKEND`, `S3_…` | No | `local` (default) or `s3` |
| `MALWARE_SCANNER` | No | `none` (default) or `clamav` |

All settings with explanations: [`backend/.env.example`](backend/.env.example), [`.env.example`](.env.example) for Docker, [`frontend/.env.example`](frontend/.env.example). Never commit a filled `.env`.

## 9. API

81 operations under `/api/v1`. The backend shows them at `http://127.0.0.1:8000/docs`. Except for health and sign-in, each call needs `Authorization: Bearer <token>` or, for downloads, a signed link.

| Group | Examples |
|---|---|
| Sign-in | `POST /auth/login`, `GET /auth/me`, `POST /auth/logout` |
| Documents | `POST /documents`, `GET /documents/{document_id}` |
| Denials | `POST /denials`, `POST /denials/{denial_id}/evidence`, `POST /denials/{denial_id}/explanation`, `POST /denials/{denial_id}/explanation/questions` |
| Human review | `GET /denial-reviews` |
| Assistant | `POST /chat` |
| Plans and claims | `GET /claims`, `GET /benefits/{plan_code}` |
| Cases and administration | `POST /support-cases`, `GET /admin/audit-events` |

```http
POST /api/v1/auth/login
Content-Type: application/json

{"email": "priya.member@example.test", "password": "<password>"}
```

```json
{"access_token": "<token>", "token_type": "bearer", "expires_in": 1800}
```

Errors always look the same, for example for a claim that doesn't exist or belongs to someone else (404):

```json
{
  "error": {
    "code": "RESOURCE_NOT_FOUND",
    "message": "The requested item was not found.",
    "details": [],
    "request_id": "4586c5ed-7842-4f36-b174-6cabc360308f"
  }
}
```

All operations with inputs, permissions, answers and recorded examples: [API reference](docs/api-reference.md).

## 10. Testing

```powershell
# backend/, needs the database. Deletes everything in the test database
.\.venv\Scripts\python -m pytest --cov=app --cov-branch
.\.venv\Scripts\python -m ruff check app tests scripts
```

```powershell
# frontend/
npm test
npm run test:coverage
npm run lint
npm run build
```

Browser tests: [frontend/e2e](frontend/e2e/README.md). Evaluations of search and reasons: `python -m scripts.evaluate_denial_evidence --data denials_v3 --set test`.

**Results of 2026-12-30**

| Tests | Result |
|---|---|
| Backend | 1,483 passed, 2 skipped; 93% coverage with branches |
| Frontend | 253 passed; types, lint and build clean |
| Browser (Chrome) | 39 of 39 |

| Evaluation, small synthetic sets, first run | Result |
|---|---|
| Reasons for denial exactly right, 75 notices in new wording | **26 of 75**, no wrong category, the rest unclear |
| Search for plan rules, 55 questions | Recall@5 0.927, MRR 0.832. No clear difference to searching by meaning alone |
| Explanations without any problem, 24 notices | 20 of 24 |
| Citations found in their source | 173 of 173 |
| Questions answered as expected | 32 of 44 |

They don't show how IHSA would do with real letters. Methods, limits and failures: [testing and evaluation](docs/testing-and-evaluation.md). Earlier rounds: [history](docs/ihsa-2.0/results-history.md).

## 11. Limitations

- **Data.** Everything is synthetic, and the team wrote the test sets. No real notices, users or insurer systems were involved.
- **New wording.** Reasons are recognised by rules, and most new phrasings end up as "unclear".
- **Outside services.** Claude, the translation service, S3 and ClamAV were never used live.
- **OCR.** Printed scans were tested on a few samples. Handwriting is experimental. Tesseract was never run here.
- **Languages.** No native speaker has checked the Telugu and Hindi texts, and they aren't medically validated.
- **Voice.** Only synthesized English voices were measured.
- **Deployment.** IHSA was never deployed. The Docker images were tested only in CI.
- **Security.** No independent test and no compliance assessment. Don't use it with real patient data.
- **Not built.** Self-registration, password reset by email, single sign-on, provider–member relationships, email or text-message notifications, connection to an insurer or another outside system.

Everything in detail: [release report](docs/release-report.md).

## 12. Documentation

| Topic | Document |
|---|---|
| What each role can do | [Role guide](docs/role-guide.md) ([PDF](docs/IHSA-Role-Guide.pdf)), [in full](docs/roles-and-operations.md) |
| Data exchange in the health standard format | [FHIR](docs/fhir.md) |
| Real-world operations: built and planned | [Real-world operations](docs/real-world-operations.md) |
| How to use it | [User guide](docs/user-guide.md) |
| How it is built | [Architecture](docs/architecture.md), [database](docs/database-design.md), [AI and RAG](docs/ai-and-rag.md), [API](docs/api-reference.md) |
| How to run it | [Setup and deployment](docs/setup-and-deployment.md) |
| How safe and how good it is | [Security and privacy](docs/security-and-privacy.md), [testing and evaluation](docs/testing-and-evaluation.md) |
| State of the project | [Release report](docs/release-report.md) |
| Presenting it | [Guide with 20 slides and notes](docs/presentation/presentation-guide.md) |

<details>
<summary>Documents of each development phase (they describe the state at that time)</summary>

| Topic | Where |
|---|---|
| Requirements, roles, architecture, data model, API contract, AI design, security | [docs/phase-1/](docs/phase-1/README.md) |
| Backend setup, environment variables, API overview, troubleshooting | [backend/README.md](backend/README.md) |
| Frontend | [frontend/README.md](frontend/README.md), [docs/phase-3/](docs/phase-3/) |
| IHSA 1.0 phases: RAG, tools, Document AI, escalation and audit, verification and deployment | [docs/phase-4/](docs/phase-4/) … [docs/phase-8/](docs/phase-8/) |
| IHSA 2.0 upgrade plan and phases 1–15 | [docs/ihsa-2.0/upgrade-plan.md](docs/ihsa-2.0/upgrade-plan.md) |
| Final benchmark and release checklist | [docs/ihsa-2.0/phase-7-benchmark-report.md](docs/ihsa-2.0/phase-7-benchmark-report.md), [docs/ihsa-2.0/phase-7-integration-and-evaluation.md](docs/ihsa-2.0/phase-7-integration-and-evaluation.md) |
| Phase 8 fixes, second held-out set, browser suite | [docs/ihsa-2.0/phase-8-benchmark-fixes.md](docs/ihsa-2.0/phase-8-benchmark-fixes.md), [frontend/e2e/README.md](frontend/e2e/README.md) |
| Phase 9 staff aids: handoff summaries, similar cases, operations analytics | [docs/ihsa-2.0/phase-9-staff-operations.md](docs/ihsa-2.0/phase-9-staff-operations.md) |
| Phase 10 explainability, private storage and download links, PII helper, CI checks | [docs/ihsa-2.0/phase-10-explainability-storage-pii-ci.md](docs/ihsa-2.0/phase-10-explainability-storage-pii-ci.md) |
| Phase 11 evaluation round 3 (fixes, third held-out set `final_v3`) | [docs/ihsa-2.0/phase-11-evaluation-round-3.md](docs/ihsa-2.0/phase-11-evaluation-round-3.md) |
| Phase 12 voice input and read-aloud | [docs/ihsa-2.0/phase-12-voice-input.md](docs/ihsa-2.0/phase-12-voice-input.md) |
| Phase 13 document classification by similarity (fourth held-out set `final_v4`) | [docs/ihsa-2.0/phase-13-document-classification.md](docs/ihsa-2.0/phase-13-document-classification.md) |
| Phase 14 readiness under new labels: fields by elimination (fifth held-out set `final_v5`) | [docs/ihsa-2.0/phase-14-readiness-new-wordings.md](docs/ihsa-2.0/phase-14-readiness-new-wordings.md) |
| Phase 15 document type under new titles (sixth held-out set `final_v6`) | [docs/ihsa-2.0/phase-15-document-type.md](docs/ihsa-2.0/phase-15-document-type.md) |
| Denial Explanation Assistant: Phase 1 audit and design | [docs/denial-assistant/phase-1-audit-and-design.md](docs/denial-assistant/phase-1-audit-and-design.md) |
| Denial Explanation Assistant: Phase 2 intake and extraction (API, results, screenshots) | [docs/denial-assistant/phase-2-intake-and-extraction.md](docs/denial-assistant/phase-2-intake-and-extraction.md) |
| Denial Explanation Assistant: Phase 3 classification and hybrid RAG (API, evaluation, example) | [docs/denial-assistant/phase-3-classification-and-evidence.md](docs/denial-assistant/phase-3-classification-and-evidence.md) |
| Denial Explanation Assistant: Phase 4 customer explanations (API, checks, evaluation, screenshots) | [docs/denial-assistant/phase-4-explanations.md](docs/denial-assistant/phase-4-explanations.md) |
| Denial Explanation Assistant: Phase 5 customer workflows (journey, roles, browser test report, screenshots) | [docs/denial-assistant/phase-5-customer-workflows.md](docs/denial-assistant/phase-5-customer-workflows.md) |
| Denial Explanation Assistant: Phase 6 human review (workflow, architecture, API, screenshots) | [docs/denial-assistant/phase-6-human-review.md](docs/denial-assistant/phase-6-human-review.md) |
| Denial Explanation Assistant: Phase 6 security audit and evaluation (problems, tests, remaining risks) | [audit](docs/denial-assistant/phase-6-security-audit.md), [evaluation](docs/denial-assistant/phase-6-security-evaluation.md) |
| Denial Explanation Assistant: Phase 7 testing and evaluation (strategy, results, problems found) | [report](docs/denial-assistant/phase-7-report.md), [strategy](docs/denial-assistant/phase-7-testing-strategy.md), [dashboard](docs/denial-assistant/phase-7-dashboard.html) |
| Phase 16 kit for writing the end-to-end held-out set `final_v7` | [docs/ihsa-2.0/final-v7-kit/README.md](docs/ihsa-2.0/final-v7-kit/README.md) |

</details>

**Contributing.** Changes go through pull requests; CI has to pass. Use synthetic data only, never commit secrets, and don't change evaluation labels after a run. After changing the API or the tables, run `python -m scripts.build_reference_docs` from `backend/`.

**License.** None has been chosen yet, so all rights stay with the authors.
