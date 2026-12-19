# final_v6: sixth held-out set (document type)

Written on 2026-12-19 for IHSA 2.0 Phase 15 and **frozen before any Phase 15 change was written or run on it**.
Phase 14 showed that readiness on new wordings is now limited by document type (request forms and referrals
under new titles left UNRECOGNIZED, a request form typed as a clinical note by a rule keyword). This set measures
document type under new titles; most field labels are the standard ones so that fields do not hide the effect.

| File | Contents | SHA-256 at freeze |
|---|---|---|
| `documents.json` | 20 uploads (J-01..J-20), 4 packet-only documents (Q-01..Q-04), 8 readiness packets (U-01..U-08) | `ad75e57964bd6e39357cda94b2f09200150da422fd564e4929fbbfc9acf7f9f5` |

Measured with `benchmark_final.py run --set final_v6 --sections documents,readiness,security`.

## How it was written

- From the synthetic seed only (members SYN-M-000001..3, their claims, the three fictional requirement sets).
- Every document title is new (checked against final_v1..final_v5). All ten types appear; four request forms,
  four referrals and five clinical notes, because those decide readiness.
- Traps: a spine note whose plan says "refer to spine surgery", a "Pathology Consultation Report" (a report, not a
  referral), a "Cardiology Consultation Note" (a note), an echocardiogram report offered in place of a note, and a
  letter-style referral labelled only with the member number.
- Two decoys must stay UNRECOGNIZED: a hotel folio laid out like a bill and a school permission slip laid out
  like a signed form. One exact duplicate and one scanned page (OCR) are included.
- Expected fields and checklist items worked out by hand as in earlier sets.

## Limits

Written by the same author who builds the Phase 15 change, on the same day, knowing which failures Phase 15
targets; a set written by someone else would be a stronger test. Small (20 uploads, 8 packets).

## Errata

None at freeze. Labels are never edited after scoring; any mistake found later is listed here.
