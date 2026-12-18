# IHSA 2.0 Phase 10: explainability, private storage, PII helper, CI checks

Date: 2026-12-18. Synthetic prototype data only; not an Evernorth product. Nothing here is a regulatory
certification, a production-readiness claim or a security guarantee.

## 1. Explainability: "Why this answer?" and "Why this status?"

The roadmap asked to "prioritize evidence provenance over opaque explanations". Both explanations are read from
what was stored when the result was produced. Nothing is run again, so an explanation can't drift from the
result it explains, and nothing is inferred that wasn't recorded.

**Answers.** `GET /api/v1/chat/messages/{id}/explanation` (only the person who asked; every view is audited as
`ANSWER_EXPLANATION_VIEWED`). It shows:

- how the question was read: intent, route, the specialists that handled it, routing confidence and its signals;
- the steps that ran and the tools each called;
- every knowledge search: the wording searched (and how it differed from the question), the relevance threshold,
  the best score, the decision (supported, low relevance, no match, outdated only, conflicting) in plain words,
  and the top 8 candidate passages with their score and why each was or wasn't used: cited, read but not cited,
  superseded version, below threshold, not needed, over the text budget;
- the records the tools read (claims, plan benefits, requirements, the caller's uploaded documents);
- citations, missing information, and the limits of the explanation (for example: routing confidence is a
  rule-based score, not the probability that the answer is correct).

To make this possible the pipeline now stores a search log with each answer (`records` kind `retrieval`, hidden
from the normal chat response). Answers saved before Phase 10 have no log; the view says so.

**Checklist items.** `GET /api/v1/authorization/checklists/{id}/items/{code}/explanation` (same access as the
checklist: the creator, or the agent assigned to a case that links it; audited as
`CHECKLIST_ITEM_EXPLANATION_VIEWED`). It shows the rule in plain words, when that rule gives each status, the
rule's own decision text, what it found in each submitted document (value, validation status, page), the
evidence links, the requirement source, any staff review and the rules version. The status is never recomputed.

**UI.** A "Why this answer?" panel under each assistant answer, and "Why this status?" under each checklist item.
Both load only when opened (no request or audit row otherwise). The explanation text is in English; the panel
title is translated.

## 2. Private document storage and short-lived download links

- **Storage backends.** `DOCUMENT_STORAGE_BACKEND=local` (default, the private volume as before) or `s3`: a
  private bucket on an S3-compatible service (credentials only from the environment, optional server-side
  encryption). Same validated keys (`uploads/{uuid}`, `quarantine/{uuid}`), and objects are never overwritten.
  The readiness check (`/health/ready`) reports storage unavailable when the bucket doesn't answer or its policy
  or ACL makes it public (best effort: a provider that doesn't support those calls is skipped).
- **Download links.** `POST /api/v1/documents/{id}/download-link` returns a link to the API (never to the
  bucket) that works for `DOCUMENT_LINK_TTL_SECONDS` (default 300, at most 900). The link is HMAC-SHA256 signed
  and names the document, the user and that user's sign-in. On every use the server checks the signature and
  expiry, that the sign-in wasn't logged out, and that the user may still read the document (deleted, expired
  and quarantined files are refused), then audits `DOCUMENT_DOWNLOADED`. Refusals are audited as
  `DOCUMENT_DOWNLOAD_DENIED` with the reason. Responses are `attachment`, `no-store`, `nosniff` and sandboxed.
- **Retention.** Unchanged from IHSA 1.0: documents expire after `DOCUMENT_RETENTION_DAYS` (default 30, a
  provisional value: no organizational policy was provided) and `scripts/cleanup_expired.py` deletes expired
  files; it uses the same storage interface, so it works for both backends.
- **What was verified.** The S3 backend was tested against moto's in-process S3 emulation (unit tests and an
  API test that uploads, links and downloads). It was **not** tested against MinIO or AWS. The MinIO image could
  not be found on Docker Hub when this phase was built, so compose only passes `S3_*` settings through to a
  service you provide.

## 3. PII detection helper

`app/privacy/pii.py` is a rule-based detector for emails, phone numbers, SSNs, payment card numbers (checksum),
dates of birth near a cue, member IDs, medical record numbers, street addresses and names after a cue ("my name
is", "Patient:", "Dr."). It is a helper, not a guarantee. Where it is used:

| Place | What happens |
|---|---|
| Chat | SSNs and payment card numbers are masked before the message is stored, searched or sent to a model, and the reply explains why (en/te/hi). Audit `CHAT_PII_MASKED` records kinds and counts only. |
| Answer feedback comments | Every detected kind is masked before storing; the audit row gets kinds and counts. |
| Knowledge-gap topics (admin) | Personal details are removed before topic words are picked. |

Presidio was considered (roadmap) but not added: it needs a large spaCy model in the image, and its
named-entity recognizer was not validated here. The module's interface would allow swapping it in.

### Evaluation (synthetic, hand-labelled)

Sets: `backend/data/evaluation/pii/dev.json` (35 texts, 41 spans) and `test.json` (35 texts, 29 spans, 11 texts
with no PII). The test set was written and frozen (SHA-256 `e65403968530…f3150a`) before the detector was run on
it and was not used for tuning; labels are not edited after scoring. A prediction is correct when its kind
matches a labelled span and they overlap. Run 2026-12-18, Python 3.12, Windows 11, `scripts/evaluate_pii.py`.

| Set | Precision | Recall | Texts without PII left untouched |
|---|---|---|---|
| dev (written alongside the rules) | 41/41 | 41/41 | 9/9 |
| **test (held out)** | **26/26** | **26/29 (0.90)** | **11/11** |

Test misses: a name with no cue ("My nephew Rohan"), a lowercase name ("my name is deepa") and an Indian mobile
number with no cue or `+91` prefix ("98480 22338"). Per kind on test: names 6/8, phones 4/5, every other kind
complete. The dev score says nothing beyond "the rules do what they were written to do".

Corpus scan: run over the 9 synthetic plan documents, the detector flagged 2 strings, both the fictional
member-ID format example `SYN-M-000000`. Plan documents are not masked anywhere.

Limits: tiny sets written by the project team in the same style as the rules; real member text has names without
cues, typos, other languages and other formats. Results: `backend/data/evaluation/results/pii_eval_*_v1.json`.

## 4. CI: migration checks and Docker build

`.github/workflows/ci.yml` now also:

- checks there is exactly one Alembic head, then downgrades to base, upgrades to head again and runs
  `alembic check` (verified locally on a scratch database before committing);
- builds the backend and frontend images and starts the compose stack with throwaway secrets, then checks
  `/health/live`, `/health/ready` (database, schema at head, storage writable), an unauthenticated 401, a 410 for
  a bogus download link, the frontend page, and that the API runs as the non-root user.

Docker isn't running on the development machine, so the Docker job is verified only by CI. It shows that the
images build and start; it is not a deployment.

## 5. Tests

New: `tests/api/test_ihsa2_phase10_explain.py` (explanations, chat and feedback masking),
`tests/api/test_ihsa2_phase10_downloads.py`, `tests/unit/test_phase10_storage_links.py`,
`tests/unit/test_phase10_pii.py`, frontend `components/Explanations.test.tsx` and `pages/phase10.test.tsx`. The
route contract test lists the three new authenticated routes and the one signed-link route.

## 6. Not done in this phase

Evaluation round 3 (fixes for the `final_v2` failures, measured on a new held-out `final_v3`) is the next
phase. Deferred per the roadmap: voice, knowledge graph, predictive workload analytics, cloud deployment.
