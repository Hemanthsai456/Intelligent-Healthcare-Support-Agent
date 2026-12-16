# IHSA 2.0 — Phase 4: Prior authorization 2.0 (evidence-linked readiness)

Status: **implemented** (2026-12-17). Synthetic prototype. A readiness checklist checks whether documentation
appears complete; it is never an authorization decision, and nothing in this phase approves or denies anything.

## What changed

| What | Where | Stored |
|---|---|---|
| Evidence links: each checklist item points at the document, page and value it rests on, with the value's character offsets in the page text and its role (supports, conflicts, unreadable, doesn't match the format, document found, type not recognised) | `app/documents/packet.py` (`links`), `checklist_evidence_links` table | the extracted value only (max 300 chars), offsets, page; no other page text |
| Packet consistency: the same fact stated differently across documents, dates in an impossible order, a form naming another procedure | `packet.consistency`, `authorization_checklists.consistency_findings` | kind, field, each value and where it was found |
| A concrete next step per item that isn't satisfied | `packet.next_step`, `authorization_checklist_items.next_step` | one sentence built from the requirement's own source phrase and the evidence |
| Staff check of an item, recorded next to the computed status | `checklist_item_reviews` table, `readiness_service.review_item` | decision, optional note, reviewer, time |
| Staff checks of linked values from the Phase 3 document review queue | shown on each link | read from `document_review_items` |

```mermaid
flowchart LR
    D[Analyzed documents<br/>fields + offsets] --> R[Readiness rules<br/>per requirement]
    R --> L[Evidence links<br/>doc / page / quoted value]
    R --> N[Next step<br/>per open item]
    D --> C[Consistency check<br/>across the packet]
    C -->|contradictions| O{Overall}
    R --> O
    O --> K[(Checklist)]
    K --> Q[Assigned support agent:<br/>readiness items to check]
    Q --> S[Staff check stored<br/>next to the computed status]
```

### Rules version 2.0

`readiness_rules.overall()` now takes the number of contradictions. A packet whose items all pass on their own
but whose documents disagree (for example the referral is dated after the request) is
`MANUAL_REVIEW_REQUIRED`, not `DOCUMENTATION_APPEARS_COMPLETE`. Missing or unreadable items still make it
`DOCUMENTATION_INCOMPLETE`. Item statuses are unchanged from 1.0; the Phase 6 document evaluation still
scores 100% (54/54 items, 10/10 scenarios).

### Consistency check

Compared across all documents of the packet, using only values that passed validation:

- member number, procedure code, requested service date, ordering provider identifier: two or more different
  values → `VALUES_DIFFER`, with every value and its document and page;
- a value the extractor already found twice with different values inside one document → `VALUES_DIFFER`;
- a procedure code that isn't the checklist's procedure → `PROCEDURE_MISMATCH`;
- referral date after request date, request date after requested service date, admission after discharge,
  sample collection after report → `DATE_ORDER`.

The check never picks a value. The finding is shown to the uploader and the reviewer, listed in the
reviewer summary and counted in the audit event (`contradiction_count`).

Names are not compared: the forms name different people on purpose (the ordering provider on the request,
the referring provider on the referral), so a name comparison would mostly produce false conflicts.

### Next steps

Deterministic templates over the requirement and its evidence, for example:

- missing document: "Upload a referral letter from the referring provider." (the requirement's source phrase);
- missing field: "Add the ordering provider NPI to the prior authorization request form and upload it again."
  (the form is the document type whose schema holds that field);
- unreadable value: "Upload a clearer copy of form.pdf (page 1) so the member number can be read.";
- conflicting values: "Check which member number is correct ('SYN-M-000001' in form.pdf p.1 or
  'SYN-M-000099' in referral.pdf p.1), correct the wrong document and upload it again.";
- manual-only requirement: "A support reviewer checks this item by hand: …".

No step gives advice about care, coverage or the likely outcome. The chat assistant's readiness answer lists
the same steps (in English, labelled as such in Telugu and Hindi) and the contradictions.

### Staff review of items

- `GET /api/v1/authorization/review-queue`: items that aren't satisfied and that no person has checked yet,
  on checklists linked to the caller's assigned, non-cancelled cases.
- `POST /api/v1/authorization/checklists/{id}/items/{requirement_code}/review` with
  `EVIDENCE_CONFIRMED`, `EVIDENCE_INSUFFICIENT` or `MORE_INFORMATION_NEEDED` and an optional note. There is
  no approve or deny decision.
- New permission `readiness:review:case_linked` (support agents). Anyone else gets 403; an agent whose case
  isn't linked gets 404 and an `ACCESS_DENIED` audit with `NOT_CASE_LINKED`.
- One check per item (409 `ITEM_ALREADY_REVIEWED`). The item's computed status and the checklist's overall
  status never change; the check is shown next to them, to the owner too. Audited as
  `READINESS_ITEM_REVIEWED` with the requirement code and decision only.

The agent sees these items on the **Document review** page, under the document values, and opens the
checklist there with its evidence, contradictions and next steps.

### Data handling

Evidence links store the extracted value as it appears on the page (the same value already stored as the
field's raw value) and its offsets; no other document text is stored. Retention deletes the links together
with the document's extracted fields when a document expires; checklists keep their statuses and counts.

## Evaluation

`python -m scripts.evaluate_readiness_packets` builds 17 synthetic packets (MRI, extended PT and heart bypass
requirement sets; 1–3 documents each) from templates with planted gaps and conflicts, and runs the real
extraction, rules, links, consistency check and next-step code without a database. Expected statuses were
written from the rules before the first run. Results: `backend/data/evaluation/results/readiness_packets_eval_v1.md`.

| Metric | Result (2026-12-17) |
|---|---|
| Item accuracy | 100.0% (97/97) |
| Missing-item recall / precision | 100.0% (8/8) / 100.0% (8/8) |
| Contradiction precision / recall | 100.0% (8/8) / 100.0% (8/8) |
| Evidence-link correctness (quoted value found at the stored offsets; document links point at the required type) | 100.0% (98/98) |
| Next-step coverage (every open item has one, no satisfied item has one) | 100.0% (32/32), 100.0% (65/65) |
| Overall status accuracy | 100.0% (17/17) |

These packets and the rules were written by the same team, on text PDFs with a clean text layer, so the
numbers show the rules behave as designed on this wording. They are not a measure of accuracy on real
prior-authorization packets, scanned documents or handwriting.

## Tests

- `tests/unit/test_packet.py` (10): link roles and spans, next-step text per case, consistency kinds,
  overall status with contradictions.
- `tests/api/test_readiness_evidence.py` (7): links and exact offsets against the page text, next steps,
  cross-document and date-order contradictions, the staff check (status unchanged, audited, once only),
  access limits, no extra text stored.
- `tests/api/test_uploaded_documents.py`: the chat readiness answer lists the per-item steps.
- `frontend/src/pages/readiness-evidence.test.tsx`: contradictions, quoted evidence, next steps and saving
  an item check.

## Limits

- Offsets are into the text the extractor read (text layer or OCR), not page coordinates; the screen shows
  the quoted value and its place, not a highlighted image.
- Consistency covers the listed fields only; it can't tell which of two values is right.
- A staff check is one decision per item; a later change needs a new checklist.
