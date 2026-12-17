# IHSA 2.0 — Phase 6: Security and monitoring (background jobs, upload scanning, audit integrity, metrics)

Status: **implemented** (2026-12-17). Synthetic prototype on one local machine. Nothing here is a security
certification or a production-readiness claim; the limits of each control are listed with it.

## Summary

| Item | Outcome |
|---|---|
| Background jobs | PostgreSQL queue (`background_jobs`): idempotency keys, `FOR UPDATE SKIP LOCKED` claims, retries with exponential backoff, dead-letter state, stale-lease recovery. Separate worker process (`python -m app.jobs.worker`); in-process mode kept for local development |
| Upload malware scanning | Scanner hook on every upload: `none` (stored as NOT_SCANNED), `clamav` (clamd INSTREAM over TCP), `eicar-test` (demo only). Flagged files are kept under `quarantine/`, can't be opened or analyzed, and are audited |
| Audit integrity | Every audit event is hash-chained by a database trigger (position, previous hash, SHA-256 of the event). `python -m scripts.verify_audit_chain` and the Operations page detect edited or deleted events |
| Metrics | `GET /api/v1/metrics` (Prometheus text format): request counts and latency by route template, retrieval and generation timings, answers by evidence status, escalations, tool results, access denials, job runs and durations, upload scans, plus queue, worker, upload and 24-hour gauges read from the database |
| Health probes | `GET /api/v1/health/live` (process only) and `GET /api/v1/health/ready` (database, schema at the shipped migration, storage writable; 503 when not ready) |
| Alerts | Repeated access denials and repeated login failures per account in a window; one `SECURITY_ALERT_RAISED` audit event when an account crosses the threshold. The Operations report also flags dead-letter jobs, a stalled queue, a missing worker, quarantined uploads, an inactive scanner and a broken audit chain |
| Operations dashboard | Admin **Operations** page (`metrics:read`) over `GET /api/v1/admin/operations` |
| Redis + Dramatiq adapter | Not built (optional in the plan). The PostgreSQL queue needs no new service and covers the workload here |

## 1. Background jobs

Before this phase an analysis ran in FastAPI `BackgroundTasks` inside the API process: no retries, and a crash
left the document job RUNNING until a startup sweep failed it.

Now `POST /documents/{id}/analyze` writes the document job **and** a `background_jobs` row in the same
transaction, keyed `document_analysis:<job id>`. Enqueuing the same key twice returns the existing job.

| Step | Behaviour |
|---|---|
| Claim | `UPDATE … WHERE id = (SELECT … WHERE status='QUEUED' AND run_after <= now() ORDER BY run_after FOR UPDATE SKIP LOCKED LIMIT 1)`; two workers never take the same job and never block each other |
| Transient failure | Storage unreadable, or the analysis slots are busy: the document job goes back to QUEUED and the background job is retried after `JOB_RETRY_BASE_SECONDS × 2^(attempt-1)` |
| Final attempt | Runs the analysis to an honest result: the document job is FAILED with its error code instead of being retried |
| Dead letter | A job that fails every attempt, or a worker that disappears on the last one, becomes DEAD; the document job is marked FAILED ("could not be completed after several attempts"). Dead jobs are listed on the Operations page |
| Stale lease | A RUNNING job whose lock is older than `2 × job timeout + 30 s` is reaped: requeued, or dead-lettered if it was the last attempt |
| Heartbeat | Each runner upserts `worker_heartbeats` (last seen, succeeded, failed). With `JOB_RUNNER=worker` and no worker seen in a minute, the report raises WORKER_MISSING |

`JOB_RUNNER=in_process` (the default for local runs) still works with one command: after the response, the
API claims that job itself, waits out retries, then processes up to five other due jobs. `compose.yaml` sets
`JOB_RUNNER=worker` and adds a `worker` service (scale with `--scale worker=N`).

## 2. Upload malware scanning

The scanner runs after the existing checks (type, size, page count, encryption, duplicates) and before the
file is stored.

| Scanner result | What happens |
|---|---|
| CLEAN | Stored under `uploads/`, `scan_status=CLEAN`, engine recorded |
| INFECTED | Stored under `quarantine/` with `scan_status=QUARANTINED` and the signature name; `DOCUMENT_QUARANTINED` audit event (DENIED, `MALWARE_DETECTED`); the upload returns **422 FILE_QUARANTINED**. Opening the text or analyzing it returns **409 DOCUMENT_QUARANTINED**. Uploading the same file again gets the same answer |
| Scanner unreachable, `MALWARE_SCAN_REQUIRED=true` | Nothing stored; `DOCUMENT_UPLOAD_REJECTED` (`SCAN_UNAVAILABLE`); **503 SCAN_UNAVAILABLE** |
| Scanner unreachable, not required | Stored as NOT_SCANNED with the engine name, so the gap is visible |
| `MALWARE_SCANNER=none` | Stored as NOT_SCANNED; the Operations page shows an info alert that no engine is active |

Quarantined files keep the normal retention period and are deleted by the retention job like any other upload.
The Documents page shows the scan result for every document and hides the Analyze button for quarantined ones.

**Limits.** ClamAV is not bundled with the local setup and was not run in this phase. The clamd client is
tested against a fake clamd speaking the real INSTREAM protocol (chunked stream, `OK`, `FOUND` and `ERROR`
replies, refused connection). The `eicar-test` scanner only recognises the standard anti-virus test string and
exists to demonstrate the quarantine flow; it is not protection. Compose has an optional `clamav` service under
the `scan` profile; it was checked with `docker compose config`, not started.

## 3. Audit integrity

Migration `0010` adds `chain_position`, `prev_hash` and `entry_hash` to `audit_logs` and a `BEFORE INSERT`
trigger that, under a transaction-level advisory lock, assigns the next position and computes

`entry_hash = sha256(prev_hash ‖ position ‖ id ‖ occurred_at (UTC) ‖ request_id ‖ actor ‖ role ‖ action ‖ resource ‖ outcome ‖ reason ‖ metadata)`

The application cannot choose these values: the trigger overwrites whatever is sent (tested). Existing events
were back-filled in order during the migration; the dev database verified intact afterwards (7,177 events).

`python -m scripts.verify_audit_chain` recomputes every hash in one pass, prints the head hash and exits 1 on a
problem. `--expect-head <hash>` checks that an earlier head is still part of the chain.

| Tampering | Detected? |
|---|---|
| An event edited after it was written | Yes: its hash no longer matches (tested by disabling the append-only trigger inside a test transaction) |
| An event deleted from the middle | Yes: a gap in positions (tested) |
| The oldest events removed by the retention purge | Not an error: the report says the chain starts after a purge (tested) |
| The whole chain recomputed by someone with database owner rights | **No**, unless the head hash was kept outside the database earlier: compare with `--expect-head` |

The existing append-only trigger still blocks UPDATE and DELETE for the application role.

## 4. Metrics, probes and alerts

`GET /api/v1/metrics` needs `metrics:read` (admin), like every non-public route; the route inventory test still
requires authentication on everything except the login and health probes. Label values are bounded: route
templates (`/documents/{document_id}`, never the raw path), statuses, tool names and enum values. No question
text, file names or e-mail addresses appear (tested).

Two kinds of numbers, labelled differently on the dashboard:

- **Per-process counters** (requests, latency, retrieval and generation time, tool calls, denials, uploads, job
  runs) live in memory and reset when the process restarts. With several API processes, a scraper sums them.
- **Database gauges** (queue depth by status, oldest waiting job, worker last-seen, uploads by scan status,
  24-hour analysis durations and OCR pages, answers by evidence status, escalations, tool failures, accounts over
  the alert threshold) are read at request time and are the same from every process.

"Couldn't answer from documents" counts answers whose evidence status was INSUFFICIENT or CONFLICTING, where the
assistant said so instead of answering. It is not a measure of unsupported claims in answers that were given;
that comes from the evaluation reports.

Readiness compares the database's Alembic revision with the newest migration in the code and writes and deletes
a temporary file in document storage. It reports `ok`, `behind`/`unavailable`, never version numbers or paths.

**Alert rule.** Each DENIED audit event increments a counter; when an account's denials in the last
`ALERT_DENIALS_WINDOW_MINUTES` reach exactly `ALERT_DENIALS_THRESHOLD`, a `SECURITY_ALERT_RAISED` event is
written once (tested: one alert for seven denials) and a `security_alert` warning is logged. Login failures are
grouped by the existing e-mail hash. Alerts are shown on the Operations page and exported as gauges; nothing is
sent to an external channel, and no account is locked automatically.

## 5. Tests and checks

New tests: `tests/integration/test_job_queue.py` (idempotency, SKIP LOCKED with two sessions, backoff and dead
letter, non-retryable failure, stale-lease reaping, worker run, transient storage error retried, final attempt
fails honestly, dead letter closes a stuck document job, in-process runner drains other jobs),
`tests/unit/test_scanning.py` (fake clamd, reply parsing, scanner factory, metrics text format),
`tests/api/test_security_monitoring.py` (quarantine flow, recorded clean scan, NOT_SCANNED default, required
and optional scanner outages, worker mode, metrics auth and content, operations report, probes, denial alert,
audit tamper detection, trigger-owned chain values), `frontend/src/pages/operations.test.tsx`.
Contract tests updated: route inventory (42 authenticated routes, 2 new public probes), migration head `0010`
with the two new tables, admin navigation.

Results are recorded in the commit for this phase (backend suite with coverage, frontend type check, lint,
tests and build, `alembic check`, secret scan).

## 6. Configuration

| Setting | Default | Meaning |
|---|---|---|
| `JOB_RUNNER` | `in_process` | `worker` when a worker process runs the queue |
| `JOB_MAX_ATTEMPTS` / `JOB_RETRY_BASE_SECONDS` / `WORKER_POLL_SECONDS` | 3 / 10 / 2 | Retry budget, backoff base, idle poll interval |
| `MALWARE_SCANNER` | `none` | `clamav` or `eicar-test` (demo) |
| `CLAMAV_HOST` / `CLAMAV_PORT` / `CLAMAV_TIMEOUT_SECONDS` | 127.0.0.1 / 3310 / 10 | clamd address |
| `MALWARE_SCAN_REQUIRED` | `true` | Refuse uploads while the scanner is unreachable |
| `ALERT_DENIALS_THRESHOLD` / `ALERT_DENIALS_WINDOW_MINUTES` | 5 / 15 | Alert rule |
| `ALERT_QUEUE_STALLED_MINUTES` | 10 | Oldest waiting job before QUEUE_STALLED |

## 7. Known limits

- Per-process metrics reset on restart; there is no Prometheus server or alert delivery in this setup.
- The audit chain needs an externally kept head hash to detect a complete rewrite by a database owner.
- ClamAV was not run; the eicar-test scanner is for demonstrations only.
- The queue polls PostgreSQL every two seconds when idle; LISTEN/NOTIFY was not needed at this volume.
- The worker container has no HTTP health check; its liveness is its heartbeat row.
