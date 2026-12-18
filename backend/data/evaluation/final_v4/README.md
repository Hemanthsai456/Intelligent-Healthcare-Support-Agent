# final_v4: fourth held-out set (documents and readiness)

Written on 2026-12-18 for IHSA 2.0 Phase 13 and **frozen before any Phase 13 change was written or run on it**.
Phase 13 replaces "one rule per title style" document classification; this set measures whether the new approach
works on wordings it was not built from.

| File | Contents | SHA-256 at freeze |
|---|---|---|
| `documents.json` | 17 uploads (G-01..G-17), 4 packet-only documents (N-01..N-04), 7 readiness packets (S-01..S-07) | `e0caae4b81921085b8805ed12c6aca98bffe82f66fab7fcb9a0629f74bd5c5dc` |

There is no `rag.jsonl` or `scenarios.json`: Phase 13 does not change the assistant, so only documents and
readiness are measured (`benchmark_final.py run --set final_v4 --sections documents,readiness,security`).

## How it was written

- From the synthetic seed only (members SYN-M-000001..3, their claims, the three fictional requirement sets).
- Every document title, and most field labels, are worded differently from final_v1, final_v2, final_v3 and the
  samples (for example "Pre-Service Review Request", "Surgical Precertification", "Consultation Request",
  "Encounter Summary", "Patient Account Detail", "Blood Chemistry Panel", "Medication Order").
- All ten document types appear. Claim support letter, medical report and insurance form are tested for the first
  time.
- Two decoys must stay UNRECOGNIZED: a car service invoice (laid out like a bill, but not a health document) and a
  community garden notice. One near-duplicate, one exact duplicate and one scanned page (OCR) are included.
- Expected fields are what a careful reader finds on the page, normalised as in earlier sets (ISO dates, amounts
  with two decimals, durations as "N weeks/months").
- Expected checklist items follow the requirement sets' rules (§ readiness_rules), worked out by hand.

## Limits

Written by the same author who builds the Phase 13 change, on the same day, knowing that the Phase 11 failure was
new title and label wordings. Small (17 uploads, 7 packets): one document moves a rate by about 6 points.

## Errata

None at freeze. Labels are never edited after scoring; any mistake found later is listed here.
