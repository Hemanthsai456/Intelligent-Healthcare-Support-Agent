# IHSA 2.0 Phase 14: readiness when labels are worded differently

**Run date:** 2026-12-19 (UTC) · **Protocol:** `backend/scripts/benchmark_final.py` ·
**Held-out data:** `backend/data/evaluation/final_v5` (frozen before any change, SHA-256 in its README) ·
**Raw results:** `backend/data/evaluation/results/final_benchmark_p14_{before,after}.json`, `phase14_comparison.md`,
regression runs `final_benchmark_p14_dev_v{1,2,3,4}.json` and `phase14_regression_v{1,2,3,4}.md`

All data is synthetic. These numbers describe behaviour on small synthetic sets written by the project team. They
are not clinical, real-world or production accuracy, and they do not certify anything.

## 1. Summary

Phase 13 left overall readiness status at 3/7 on `final_v4`, mostly because fields such as the provider NPI,
the referral date and the referring provider were missed under new labels ("Surgeon identifier", "Written",
"Referred by"). Phase 14 adds two small steps, neither of which needs a model:

- **Fields by elimination (value shape).** After the rules and the meaning step, if exactly one field of a shape
  (a date, a person's name, a duration, a 10-digit identifier...) is still missing, and exactly one labelled line
  that no other field used has a value of that shape, that value is taken. Two candidates, or two missing fields
  of the same shape, mean nothing is taken and a person decides. Contact and account labels (phone, fax,
  account...) are never used. Such values are stored with their own provenance, `VALUE_SHAPE`, and a lower
  field confidence (0.6), and the documents page says "the only value on the page with this shape; please check".
- **No health content, no health type.** A page with no member number and no health word is no longer typed by
  a rule keyword alone ("invoice"); it stays UNRECOGNIZED and goes to a person. Pages with a recognised title are
  not affected.

On the new held-out set `final_v5`, **field recall went from 0.657 to 0.714 with precision staying at 1.0**, but
**checklist item accuracy (49/57) and overall readiness status (6/10) did not change.** The remaining readiness
misses come from documents whose type was not recognised (two request forms, a referral), not from fields
(§5). On the development set `final_v4` (in-sample for this change) overall status went from 3/7 to 6/7.

## 2. Order of work

1. **Freeze `final_v5` first** (commit `7854e7e`, pushed before any change): 17 uploads, 5 packet-only
   documents, 10 readiness packets. All titles are new; five different provider-identifier labels; traps for a
   visit note that mentions a referral, a radiology report offered in place of a note, and a narrative note.
2. **Pre-change baseline** on `final_v5` with the frozen commit. Its scores were not opened until the after run
   was finished.
3. **Development** on `final_v1`–`final_v4` only (§4), with an offline check that reproduces the harness'
   `final_v4` numbers exactly (classification 10/16, checklist items 25/40, overall 3/7) before any change.
4. **After run** on `final_v5`, once, on a fresh database. It completed with no server errors.

## 3. What changed

| Part | Change | Where |
|---|---|---|
| Fields | Elimination step `_shape_hits` after the rule and meaning steps (rules: one missing field of a shape, one unused candidate line, contact/account labels skipped, a value already used by another field is not reused, free text and amounts never filled). A line that is only a date also counts for a missing date field (a letter's date). | `app/documents/fields.py` (pipeline 9.0.0) |
| Labels | A label may end in a short note in brackets ("Physician identifier (NPI):"), so the existing keyword rules can read it. | `app/documents/fields.py` |
| Provenance | Engine `VALUE_SHAPE`, base field confidence 0.6 (rules 0.95, format 0.8, label meaning 0.7). | migration `0012`, `app/models/document.py`, `app/schemas/document.py`, `frontend/src/pages/DocumentsPage.tsx` |
| Classifier | Untitled rule results need health content (a member number or a health word); otherwise UNRECOGNIZED with the signal "no health content (rules suggested …)". | `app/documents/classifier.py` (version 3.1) |

## 4. How the settings were chosen (development data only)

- **Elimination** was checked on all four development sets with the offline check: on `final_v1`, `final_v2`
  and `final_v3` it added no wrong value (field precision stayed 1.0), and on `final_v3` it found the four fields
  still missing after Phase 13. On `final_v4` it raised the checklist items from 25/40 to 34/40.
- **Rejected: adding `final_v4` to the similarity examples.** Leave-one-out on `final_v4` (each document compared
  with every example except itself and its copies) got worse with them: 12/19 correct with 4 wrong types,
  against 13/19 with 2 wrong types without them. Documents of one set share clinic names and members, which
  pulls the comparison towards the wrong type. The examples were left as in Phase 13.
- **Rejected: picking between close types by "how many of the type's fields are found".** On `final_v4` it would
  have chosen the wrong type for G-03 and G-07: generic fields (dates, names) fit almost any type.
- The similarity thresholds were not changed.

## 5. Held-out result (`final_v5`)

Same harness, settings and seed for both runs; fresh database each. Before: commit `7854e7e`. After: `7854e7e`
plus the uncommitted Phase 14 changes under `app/` (the harness records this).

| Metric | Before | After |
|---|---|---|
| Classification accuracy | 12/16 (75.0%) | 12/16 (75.0%) |
| Field precision / recall / F1 (exact match) | 1.0 / 0.657 / 0.793 | 1.0 / 0.714 / 0.833 |
| Page reference correct (matched fields) | 46/46 | 50/50 |
| Exact duplicate detected | 1/1 | 1/1 |
| Analysis time p50 / p95 (ms) | 31 / 3,195 | 35 / 3,516 |
| Checklist item accuracy | 49/57 (86.0%) | 49/57 (86.0%) |
| Missing-item recall / precision | 2/4, 2/6 | 2/4, 2/6 |
| Manual-review routing | 11/12 | 11/12 |
| Planted contradiction detected | 1/1 | 1/1 |
| Evidence value and page correct | 36/36 | 36/36 |
| Overall readiness status correct | 6/10 | 6/10 |
| Security checks | 12/12 | 12/12 |

Field confidence: all 50 stored values were correct, 20 of them in the 0.5–0.8 band. The four new values (a
request date labelled "Prepared", a referring provider labelled "From", a note author labelled "Documented by"
and a prescription date labelled "Order date" on the scanned page) were all found by elimination.

The baseline was already higher than on `final_v4` (6/10 against 3/7): four of the five provider-identifier
labels in this set contain the word "NPI", which the existing keyword rules read, and the fifth ("National
Provider Identifier") was already matched by the Phase 13 meaning step. That is a weakness of the set (written
knowing NPI was the Phase 13 problem), not an effect of this change.

**Still wrong (reported, not tuned: `final_v5` is now spent for Phase 14):**

- **Unrecognised types block readiness.** The PT request form "Rehabilitation Continuation Request" (H-03) and the
  referral "Request for Surgical Opinion" (H-06) stayed UNRECOGNIZED ("too close to call"), and so did the
  radiology "Imaging Findings Report" (H-16). Without H-03 there is no request date, so the 30-day referral check
  is MISSING in T-07 and T-08; without H-06 the CABG referral item goes to manual review in T-04 and T-06. These
  are refusals, not wrong answers: the document goes to a person.
- **Wrong types.** The narrative note H-10 was typed as a referral letter by similarity. The PT request form P-03
  was typed as a clinical note **by the existing rules** (label word "clinician"), which made the clinical-note
  item in T-09 SATISFIED when it should be MISSING. This is the most harmful miss: a false "present".
- **Two missing dates.** On H-04 both the requested service date ("Exam wanted on") and the request date
  ("Completed on") were missing, so elimination correctly took neither and REQ-MRI-01 stayed MISSING in T-03.

## 6. Regression on the development sets

Run after the change with sections documents and readiness, compared with the runs after Phase 13. `final_v4`
was used for development in this phase, so its gain is in-sample.

| Set | Classification | Field F1 | Checklist items | Overall status |
|---|---|---|---|---|
| `final_v1` | 14/14 → 14/14 | 1.0 → 1.0 | 53/53 → 53/53 | 9/9 → 9/9 |
| `final_v2` | 11/11 → 11/11 | 1.0 → 1.0 | 29/29 → 29/29 | 5/5 → 5/5 |
| `final_v3` | 13/13 → 13/13 | 0.964 → 1.0 | 33/34 → 34/34 | 5/6 → 6/6 |
| `final_v4` (dev now) | 10/16 → 11/16 | 0.735 → 0.819 | 25/40 → 34/40 | 3/7 → 6/7 |

No regression. On `final_v4` the car service invoice decoy (G-14) now stays UNRECOGNIZED, and field precision
rose from 0.923 to 0.935. The planted member-number contradiction (S-07) is still not found, because its second
document stays UNRECOGNIZED and an unrecognised document has no fields to compare.

## 7. Limits

- Small sets: one packet moves overall status on `final_v5` by 10 points.
- `final_v5` was written by the same author who built the change, on the same day; as noted, most of its NPI
  labels turned out to be readable by the old rules. A set written by someone else would be a stronger test.
- Elimination is only as good as the rule that one value of a shape is left. A form with an unlabelled second
  date or a 10-digit number that is not an NPI could feed the wrong field; the lower confidence (0.6) and the
  "please check" note send such values to the review queue.
- The remaining readiness problem is document type, not fields. Wrong types (H-10, P-03) are more harmful than
  UNRECOGNIZED, because UNRECOGNIZED goes to a person.
- **Behaviour change:** an untitled page with no member number and no health word (for example a bill showing
  only "Statement of charges", a date and an amount) is now UNRECOGNIZED and goes to a person, because it
  cannot be told apart from a non-health invoice. Two existing tests were updated: the agent test bill now
  carries a member number, and a Phase 11 test now expects "Referred by: Dr. Ana Wu" to be found as the
  referring provider (it still checks that an office name is never taken as a name).
- The system never approves or denies anything: a checklist is evidence for a person to review.

## 8. Tests

- `tests/unit/test_phase14_value_shape.py` (13 tests): elimination for NPI, person and date fields, refusal with two
  candidates or two missing fields, contact labels skipped, no reuse of a value, free text never filled, bracketed
  labels, the health-content gate and the version numbers.
- `tests/api/test_ihsa2_phase14_value_shape.py`: a value found by elimination is stored through the database with
  engine `VALUE_SHAPE` and a lower confidence (the check constraint from migration `0012`).
- `tests/integration/test_migrations.py`: head is `0012`.
