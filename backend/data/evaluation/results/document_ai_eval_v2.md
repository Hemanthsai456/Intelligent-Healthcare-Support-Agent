# Document AI 2.0 evaluation (synthetic labelled set v2.0)

- Run: 2026-12-16T17:30:34+00:00 · documents: 20 · labelled fields: 45
- Synthetic documents written by the project team, rendered as text PDFs and generated images; no OCR. The wording differs from the unit tests, but the same team wrote the rules, so this shows the rules work as designed on this set. It is not a measure of accuracy on real documents.

| Metric | Result |
|---|---|
| Classification accuracy (11 classes incl. UNRECOGNIZED) | 100.0% (20/20) |
| Field exact match (normalized value) | 100.0% (45/45) |
| Field precision / recall / F1 | 1.000 / 1.000 / 1.000 |
| Page reference correct (of values found) | 100.0% (45/45) |
| Quality checks matching the label | 100.0% (10/10) |
| Duplicate detection | 100.0% (3/3) |

## Classification by type

| Type | Correct |
|---|---|
| CLAIM_SUPPORT_LETTER | 100.0% (1/1) |
| CLINICAL_NOTE_SUMMARY | 100.0% (1/1) |
| DISCHARGE_SUMMARY | 100.0% (1/1) |
| INSURANCE_FORM | 100.0% (1/1) |
| ITEMIZED_BILL | 100.0% (3/3) |
| LAB_REPORT | 100.0% (2/2) |
| MEDICAL_REPORT | 100.0% (2/2) |
| PA_REQUEST_FORM | 100.0% (2/2) |
| PRESCRIPTION | 100.0% (2/2) |
| REFERRAL_LETTER | 100.0% (1/1) |
| UNRECOGNIZED | 100.0% (4/4) |

## Mismatches

| Where | Expected | Actual |
|---|---|---|
| (none) | | |
