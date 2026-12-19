# final_v5: fifth held-out set (readiness on new wordings)

Written on 2026-12-19 for IHSA 2.0 Phase 14 and **frozen before any Phase 14 change was written or run on it**.
Phase 13 left overall readiness status at 3/7 on `final_v4`, mostly because the provider NPI was not found under
new labels. This set measures whether readiness works when the provider identifier, referral and clinical-note
wordings are new.

| File | Contents | SHA-256 at freeze |
|---|---|---|
| `documents.json` | 17 uploads (H-01..H-17), 5 packet-only documents (P-01..P-05), 10 readiness packets (T-01..T-10) | `113062b220c9d1c4e26184c7f4f8bb7f1ad0257a39d3df3d74c77e85affab422` |

There is no `rag.jsonl` or `scenarios.json`: Phase 14 does not change the assistant, so only documents and
readiness are measured (`benchmark_final.py run --set final_v5 --sections documents,readiness,security`).

## How it was written

- From the synthetic seed only (members SYN-M-000001..3, their claims, the three fictional requirement sets).
- Every document title is new (checked against final_v1..final_v4). The five provider-identifier labels are
  "National Provider Identifier", "Provider NPI number", "Prescriber NPI", "Individual NPI" and "Clinician NPI";
  only the last appeared in an earlier set. Some common labels ("Member number", "Date of referral") repeat.
- 10 packets, 3 per requirement set plus one contradiction: four should end MANUAL_REVIEW_REQUIRED with every
  automated item satisfied, four DOCUMENTATION_INCOMPLETE (a missing referral or clinical note), one with a
  referral outside the 30-day window and one where the request form and referral name different members.
- Traps: a cardiology visit note whose plan says "Refer for surgical evaluation" (a note, not a referral), a
  radiology report offered in place of a clinical note, and a narrative note with no labels.
- Two decoys must stay UNRECOGNIZED: a pet grooming receipt laid out like a bill and a fitness club renewal with a
  "Member number" label. One exact duplicate and one scanned page (OCR) are included.
- Expected fields are what a careful reader finds on the page, normalised as in earlier sets. Expected checklist
  items follow the requirement sets' rules (`app/documents/readiness_rules.py`), worked out by hand.

## Limits

Written by the same author who builds the Phase 14 change, on the same day, knowing that new identifier and
document wordings were the Phase 13 failure. Small (17 uploads, 10 packets): one packet moves overall status by
10 points.

## Errata

None at freeze. Labels are never edited after scoring; any mistake found later is listed here.
