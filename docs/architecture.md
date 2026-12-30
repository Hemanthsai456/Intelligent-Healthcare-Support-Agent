# Architecture

How IHSA is built, as of 2026-12-30. Everything described here exists in the code. What was only simulated or never run is marked, and listed in the
[release report](release-report.md).

Related: [database](database-design.md), [AI and RAG](ai-and-rag.md), [security](security-and-privacy.md), [API](api-reference.md), [setup](setup-and-deployment.md).

## 1. Overview

```mermaid
flowchart TB
  UI["Frontend<br/>React, TypeScript, Vite"] -->|"HTTPS or localhost, JSON, bearer token"| API["API layer<br/>FastAPI, /api/v1"]
  API --> AUTH["Sign-in, roles, ownership, limits"]
  AUTH --> CHAT["Assistant<br/>supervisor and specialists"]
  AUTH --> DEN["Denial assistant<br/>evidence, explanation, questions"]
  AUTH --> DOC["Documents<br/>upload, reading, readiness"]
  AUTH --> CASE["Support cases and human review"]
  CHAT --> TOOLS["Tool executor<br/>6 allowed tools"]
  CHAT --> RAG["Hybrid search"]
  DEN --> RAG
  DOC --> JOBS["Job queue, in the API process<br/>or a separate worker"]
  JOBS --> READ["PyMuPDF, local OCR,<br/>field and denial rules"]
  TOOLS --> DB[("PostgreSQL<br/>records, passages, vectors, audit log")]
  RAG --> DB
  DEN --> DB
  CASE --> DB
  READ --> DB
  DOC --> FILES[("Private file storage<br/>folder or S3-compatible bucket")]
  READ --> FILES
  RAG --> EMB["Local embedding model<br/>bge-small-en-v1.5"]
  CHAT -. "optional, never run live" .-> LLM["Claude through the Anthropic SDK"]
  DEN -. "optional, off by default" .-> LLM
```

IHSA is one backend application, one database and one web page. It isn't split into microservices. The only optional second process is the worker that reads documents.

**The main idea:** code decides, sources prove, words come last. Rules choose what may be said, every statement names its source, and a language model, if one is
connected at all, may only change wording. It has no access to data, tools or decisions.

## 2. Parts and what they do

| Part | Where | Responsibility |
|---|---|---|
| Frontend | `frontend/src` | Pages for four roles. Shows what the backend allows; it isn't a security boundary |
| API layer | `backend/app/api/v1` | 14 route modules, input and output schemas, one error format |
| Sign-in and roles | `app/authz`, `app/core/security.py` | Password check, tokens, one map from role to permissions, audit of refusals |
| Service layer | `app/services` | Business rules and transactions. Ownership is checked here, for every record |
| Supervisor | `app/agent` | Classifies a question by rules, asks back when unsure, and runs the right specialist steps. It is a typed state machine, not a free-running agent |
| Tools | `app/tools` | Six tools behind one executor: allowlist, input check, permission, call limit, record of each call |
| Document reading | `app/documents` | File checks, text layer or OCR, document type, fields, denial details, quality |
| Job queue | `app/jobs` | Queue in PostgreSQL (`SKIP LOCKED`), retries with growing delay, end state for jobs that keep failing |
| Classification of reasons | `app/denials/reasons.py` | Ten categories by rules, each with the exact words it rests on |
| Embeddings | `app/rag/embeddings.py` | FastEmbed on the CPU, 384 numbers per passage |
| Retrieval | `app/rag/retrieval.py`, `app/denials/policy_search.py` | Two hybrid searches: one for the assistant, one for denial reasons with dates and exact identifiers |
| Evidence assessment | `app/denials/assessment.py` | Decides whether a passage states the matching rule, contradicts it or is only similar |
| Explanation | `app/denials/explanation*.py` | Chooses facts, words them in three languages, checks the result again |
| Follow-up questions | `app/denials/followup.py` | Topic by fixed patterns, answer from the same facts, or a new search |
| Human review | `app/cases`, `app/services/denial_review_service.py` | Queue, corrections, requests, written explanations, conditions for closing |
| Audit and monitoring | `app/services/audit_*.py`, `monitoring_service.py` | Hash-chained log, health checks, Prometheus metrics, alerts |
| Database | `app/models`, `backend/migrations` | 39 tables, 16 migrations |
| File storage | `app/documents/storage.py` | Private folder by default. S3-compatible storage is coded and tested with a stand-in, not with a real bucket |

### Backend

```mermaid
flowchart LR
  R[routes] --> S[services] --> P[repositories and models] --> D[(PostgreSQL)]
  R --> Z[authz]
  S --> A[agent, rag, denials, documents, cases]
  A --> P
  S --> U[audit service, own connection pool]
  U --> D
```

Audit entries of refusals are written through a second connection pool, so they stay even when the request itself is rolled back.

### Frontend

```mermaid
flowchart LR
  M[main.tsx] --> APP["App.tsx: routes with permission check"]
  APP --> PG[pages] --> F["features: auth, chat, denials, cases"]
  PG --> C[components]
  F --> SV["services: one API client<br/>token, time limit, error texts"]
  SV --> B[Backend]
```

The token is kept in `sessionStorage` and disappears with the tab. The menu comes from the permission list in `GET /auth/me`. A page opened without permission shows "not allowed",
and the backend refuses the data in any case.

### Document reading

```mermaid
flowchart LR
  U[Upload] --> V["Checks: type, content, size, pages"] --> M["Malware scan<br/>off by default"] --> ST[(Private storage)]
  ST --> Q[Job] --> T{Text layer?}
  T -->|yes| X[PyMuPDF text]
  T -->|no| O[RapidOCR, TrOCR for uncertain lines]
  X --> K[Type and fields]
  O --> K
  K --> N{Denial notice?}
  N -->|yes| DN["Reasons, dates, appeal text, conflicts,<br/>each with page and position"]
  N -->|no| RV[Fields for readiness and questions]
  K -->|uncertain| H[Review by a person]
```

### Retrieval

```mermaid
flowchart LR
  Q[Question or denial reason] --> F["SQL filter: role, plan, index state"]
  F --> D[Rank by meaning]
  F --> W[Rank by words]
  F --> E["Rank by exact identifier<br/>denial search only"]
  D --> R["Reciprocal Rank Fusion"]
  W --> R
  E --> R
  R --> A[Evidence check: relevance, rule, date, version, conflict]
```

### Human review

```mermaid
flowchart LR
  C[Customer agrees to ask a person] --> O[OPEN] -->|agent takes it| A[ASSIGNED] --> I[IN_PROGRESS]
  I -->|asks for something| W[AWAITING_USER] --> I
  I -->|every point settled and explained| R[RESOLVED]
  I -->|passes it on| E[ESCALATED] -->|administrator assigns| A
```

## 3. One denial notice from start to end

```mermaid
sequenceDiagram
  actor M as Member
  participant F as Frontend
  participant A as API
  participant J as Reading job
  participant D as Database
  actor S as Support agent
  M->>F: Chooses the notice
  F->>A: POST /documents, POST /denials
  A->>D: Store document, notice and job
  J->>D: Text, type, details with page and position
  F->>A: GET /denials/{id}, until it is read
  M->>A: Corrects and confirms the details
  M->>A: POST /denials/{id}/explanation
  A->>D: Reasons, plan rules for that plan and date, claim record
  A->>A: Choose facts, word them, check them again
  A-->>M: Explanation with sources in en, te or hi
  M->>A: Asks about the notice
  A-->>M: Answer with sources, or a clear "not found"
  M->>A: Asks for a person
  S->>A: Takes the case, corrects, explains, resolves
  A-->>M: "Checked by a person"
```

1. **Upload.** The file is checked, given a random name and stored privately. The same file again opens the existing one.
2. **Reading.** Only details that are printed are taken over. Missing, unreadable and contradicting details are marked as such.
3. **Confirmation.** A correction is stored beside the value that was read.
4. **Evidence.** Reasons are sorted into categories, the plan and the relevant date are worked out, and plan rules for that date are searched and judged.
5. **Explanation.** Each statement says what it rests on: notice, plan document, record, conclusion, missing, uncertain, or general advice.
6. **Check.** Numbers, dates, quotes, sources and promises are compared with the sources again. Whatever fails is removed.
7. **Questions** use the same facts and the same checks.
8. **A person** takes over when evidence is missing, unclear or contradictory, or when the customer wants it. The customer has to agree first.

## 4. Security in the architecture

| Topic | Design |
|---|---|
| Who are you | Argon2id passwords and signed tokens for 30 minutes. Logging out ends a token |
| What may your role do | One permission map in the code, checked by each route |
| Is it yours | Checked in the services. Someone else's record looks like one that doesn't exist |
| Providers and members | No relationship is stored, so providers have no access to member records |
| Files | Random names, never served directly. Downloads need a short-lived signed link and a second access check |
| Audit log | Can't be changed or emptied through the database's triggers; each entry contains the hash of the one before |
| Text in documents | Treated as data. It can't choose what is searched, for whom, or how the result is judged |
| People | Decide everything that needs judgement. No function approves, denies or appeals anything |

Details, tests and remaining risks: [security and privacy](security-and-privacy.md).

## 5. When something fails

| Failure | What happens |
|---|---|
| Wrong, damaged or oversized file | Refused with a reason. Nothing is stored |
| The same upload twice | The existing document is returned |
| Scanner switched on but not reachable | The upload is refused, unless this is configured otherwise |
| Reading fails for a moment | The job is tried again, three times in total, with a growing delay. Then it ends as failed and appears on the Operations page |
| OCR missing, too slow or unsure | The page is reported as unreadable. Nothing is guessed, and nothing on it is reported as missing |
| One page can't be drawn | That page is marked, the rest is kept |
| Embedding model missing | The denial search continues with words and identifiers and says so. The assistant answers that it isn't available |
| No plan rule found, or an outdated or contradicting one | Said in the explanation, and a person is suggested |
| Language model missing, slow or broken | The explanation keeps its fixed wording. The assistant in Claude mode answers "temporarily unavailable"; it doesn't switch modes by itself |
| A source or quote can't be confirmed | The statement is removed. If the reason itself is affected, the explanation goes to a person |
| Two people change the same case | The second save is refused with 409 |
| Database not reachable | The API answers 503 and the health check fails |

## 6. Decisions worth knowing

| Decision | Why | Price |
|---|---|---|
| Vectors as plain arrays in PostgreSQL | No extension to install, access filters and data in one query | Similarity is computed over all permitted passages, fine for this small collection only |
| Rules instead of a model for reasons and routing | Every result can be explained and repeated | New wording is often not recognised: 26 of 75 in the last test |
| Fixed texts in three languages | No invented content | Sounds less natural, and needs a native speaker's review |
| One application instead of services | Simple to run and test | Scales only as a whole, apart from the worker |
| Token in `sessionStorage` | No cookies, so no cross-site request problem | A script injected into the page could read it. React's escaping and the content security policy reduce this risk |
