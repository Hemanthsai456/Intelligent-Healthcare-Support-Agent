# IHSA 2.0 — Phase 3: Document AI 2.0

Status: **implemented** (2026-12-16). Synthetic prototype; a document check is never an approval or a denial.

## What changed

Every analysis now records, besides the fields it already extracted:

| What | Where | Stored |
|---|---|---|
| Document type from 11 classes, with a confidence and the signals used | `app/documents/classifier.py` | type, confidence, signal names (never text) |
| Quality checks (blank/unreadable pages, handwriting, resolution, blur, cut-off edges, duplicate content) | `app/documents/quality.py` | check code, PASS/WARN/FAIL, short detail; a hash of the normalized text |
| Provenance for each field: the rule that found it, its character offsets in the page text, a heuristic confidence | `app/documents/fields.py` | engine, span start/end, field confidence |
| Values a person should check | `document_review_items` table, `app/services/document_review_service.py` | the AI value (never changed) and, separately, the reviewer's decision |

```mermaid
flowchart LR
    U[Upload] --> X[Read pages<br/>text layer / OCR]
    X --> C[Classify<br/>type + confidence + signals]
    X --> Q[Quality checks<br/>+ text fingerprint]
    C --> F[Extract fields<br/>per-type schema + provenance]
    F --> R{Unsure?}
    C --> R
    Q --> R
    R -->|low confidence, conflict,<br/>bad format, unclear type,<br/>poor file| RQ[(Review queue)]
    RQ --> A[Assigned support agent:<br/>page text next to the value]
    A --> D[Decision stored next to<br/>the AI value]
```

Nothing else changed in how documents are used: the readiness checklist still evaluates the extracted fields
exactly as before (the Phase 6 evaluation is still 100% on its corpus), and a reviewer's decision does not
change a checklist. Using reviewed values in the checklist is Phase 4 (evidence-linked readiness).

## Classification

`classifier.classify(pages)` scores each category from three kinds of evidence in the first pages:
a title in the first five lines (weight 3), form labels such as `Prescriber name:` (1 each) and distinctive
keywords (0.5 each). Confidence = 0.6 × strength (score ÷ 4, capped at 1) + 0.4 × margin over the runner-up.

| Rule | Why |
|---|---|
| The four Phase 6 titles (PA request, referral letter, clinical note, claim support letter) decide alone, confidence 0.95 | Documents classified before Phase 3 get the same type now (regression tests and the Phase 6 evaluation are unchanged) |
| Two of those titles at once → `UNRECOGNIZED` | e.g. "Referral Letter and Prior Authorization Request": a person decides |
| Without a title, at least 2 points of evidence are needed | One generic label (e.g. "Amount paid:" on a receipt) is not enough |
| Confidence below 0.5 → `UNRECOGNIZED`, with the best guess kept as `runner_up` | Readiness rules already send `UNRECOGNIZED` to manual review; the guess goes to the review queue |

New types: `ITEMIZED_BILL`, `PRESCRIPTION`, `LAB_REPORT`, `DISCHARGE_SUMMARY`, `MEDICAL_REPORT`,
`INSURANCE_FORM` (the roadmap's "other" is `UNRECOGNIZED`). Each has a small field schema
(e.g. bill: member number, claim number, provider, service date, total amount). The confidence is a rule
score, **not a calibrated probability**, and the UI says so.

## Field provenance and confidence

| Engine | Meaning | Base confidence |
|---|---|---|
| `LABEL_RULE` | value next to its label (`Member number: …`) | 0.95 |
| `PATTERN_RULE` | value recognised by its format anywhere in the text (e.g. a claim number) | 0.80 |
| `LLM_GROUNDED` | optional AI reader, accepted only when the value is found verbatim on the page | 0.70 |

Field confidence = base × OCR word confidence (OCR'd values) × a validation factor (valid 1.0, low OCR
confidence 0.8, bad format 0.5, conflicting or illegible 0.3). `span_start`/`span_end` are offsets of the
value in the page text; the text itself is still never stored.

## Review queue

An item is created when a value is present but uncertain: validation `LOW_CONFIDENCE`, `INCONSISTENT`,
`ILLEGIBLE`, `INVALID_FORMAT`, or field confidence below `DOCUMENT_REVIEW_BELOW` (default 0.6). Also when the
type is unclear but there was a best guess, or the file quality is `POOR`. A **missing** value is not a review
item: there is nothing to check, and the uploader is told it is missing.

| Rule | How |
|---|---|
| Who can review | the support agent assigned to a non-cancelled case that links the document (new permission `documents:review:case_linked`); everyone else gets 404 (403 for roles without the permission) and an `ACCESS_DENIED` audit event |
| What they see | `GET /api/v1/document-reviews` — items from each document's latest analysis only; the page text is read on request (`GET /documents/{id}/text`) and shown next to the value with the value highlighted |
| Decision | `POST /api/v1/document-reviews/{id}/decision` — `CONFIRMED`, `CORRECTED` (value required) or `REJECTED`, optional note. Stored next to `ai_value`; the extracted field is never changed |
| Once only | a second decision → 409 `REVIEW_ALREADY_RESOLVED`; an item from an older analysis → 409 `REVIEW_SUPERSEDED` |
| Audit | `DOCUMENT_REVIEW_DECIDED` with decision, item type and field name; no values |
| Owner's view | the document screen shows "Waiting for staff review" or the staff decision next to the field |
| Retention | review items are deleted with the document's fields when the document expires |

## Quality checks

| Check | WARN / FAIL when |
|---|---|
| `BLANK_PAGES` | a readable page has no text |
| `UNREADABLE_PAGES` | WARN: some pages couldn't be read; FAIL: none could |
| `HANDWRITING` | at least half the pages are handwritten and over 10% of words were unclear |
| `LOW_RESOLUTION` (images) | short side under 600 px |
| `BLUR` (images) | edge variance of the page interior under 60 (sharp synthetic page ≈ 2200, Gaussian blur r = 2 ≈ 7) |
| `CROPPED` (images) | over 25% of the outer border is dark |
| `DUPLICATE_CONTENT` | another current upload of the same owner has the same words (case, spacing and punctuation ignored; a different reference number or amount is a different document). Byte-identical files were already de-duplicated at upload |

Overall: `GOOD`, `NEEDS_ATTENTION` (a warning) or `POOR` (a failure). The thresholds are engineering
settings chosen on synthetic images, not tuned on real scans.

## Assistant

The Phase 2 claim follow-up plan now also recognises the requested document by its analyzed type
(`PI-01` → `ITEMIZED_BILL`, `PI-02` → `REFERRAL_LETTER`). A bill titled "Statement of charges" is found even
though it never says "itemized bill"; the step says it was "classified as that document type".
`read_my_documents` returns each upload's type (`null` when not analyzed or unrecognized).

## Database

Migration `0008_document_ai_2`: six more values in the document-type CHECK; job columns
`classification_confidence`, `classification_signals`, `quality_status`, `quality_checks`, `text_sha256`;
field columns `engine`, `span_start`, `span_end`, `field_confidence`; table `document_review_items` with
CHECKs that a resolved item has a decision, reviewer and time, and a correction has a value. The downgrade
maps Phase 3 types back to `UNRECOGNIZED`. Up → down → up and `alembic check` pass.

## Evaluation

`python -m scripts.evaluate_document_ai` on `data/evaluation/document_ai_v2.json`: 20 synthetic
documents (all 11 classes, including 4 that should stay unrecognized), 45 labelled field values,
7 quality cases and 3 duplicate pairs. Results: `data/evaluation/results/document_ai_eval_v2.md`.

| Metric | Result |
|---|---|
| Classification accuracy | 100% (20/20) |
| Field exact match / precision / recall / F1 | 100% (45/45) / 1.000 / 1.000 / 1.000 |
| Page reference correct | 100% (45/45) |
| Quality checks matching the label | 100% (10/10) |
| Duplicate detection | 100% (3/3) |

**Read these numbers carefully.** The set is small and synthetic, and the same team wrote the documents
and the rules. Its wording is kept out of the unit tests. Classification and extraction rules were not changed
after the set was first run (they passed on the first run). One rule did change afterwards: duplicate
detection first ignored `Reference:` lines, which would call two invoices that differ only in their
reference number duplicates. That was a design fix, and a pair for it was added to the set. So it shows the rules work as designed on clean, typed
text. It says nothing about accuracy on real or scanned documents, where OCR errors, layouts and wording
will differ. The Phase 6 evaluation (`scripts/evaluate_documents.py`) is still 100% on every metric with the new
classifier (13/13 documents, 95 fields, 54 checklist items, run on this machine with local OCR).

## Tests

- `tests/unit/test_document_ai.py` (21): classification of every new type, Phase 6 titles unchanged, label-only
  evidence, weak and conflicting evidence, provenance offsets, amounts, confidence formula, which values become
  review items, quality checks on PDFs and generated images, text fingerprint.
- `tests/api/test_document_reviews.py` (8): stored confidence/quality/provenance, duplicate detection,
  new types end to end, the full review flow (not linked → 404, linked agent decides, other agent → 404,
  correction needs a value, AI value and field unchanged, audit without values), re-analysis supersedes,
  members/providers/admins get 403.
- `tests/api/test_agent_scenarios.py`: the claim plan finds a bill by its type.
- Frontend `src/pages/document-ai.test.tsx` (2): results panel and the review queue decision.

## Limits

- Rule-based classifier: new wording or layouts need new rules; a trained model would need real, consented,
  labelled data, which this prototype doesn't have.
- Field confidence is a heuristic score, not a probability.
- No page images are stored or shown; reviewers compare against the page text read again on request.
- Image quality checks run on photo/scan uploads (PNG/JPEG), not on scanned pages inside PDFs.
- Reviewer decisions don't yet feed the readiness checklist (Phase 4).
