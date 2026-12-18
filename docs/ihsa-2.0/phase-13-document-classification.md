# IHSA 2.0 Phase 13: document classification without a rule per title style

**Run date:** 2026-12-18 (UTC) · **Protocol:** `backend/scripts/benchmark_final.py` ·
**Held-out data:** `backend/data/evaluation/final_v4` (frozen before any change, SHA-256 in its README) ·
**Raw results:** `backend/data/evaluation/results/final_benchmark_p13_{before,after}.json`, `phase13_comparison.md`,
regression runs `final_benchmark_p13_dev_v{1,2,3}.json`

All data is synthetic. These numbers describe behaviour on small synthetic sets written by the project team. They
are not clinical, real-world or production accuracy, and they do not certify anything.

## 1. Summary

Phase 11 showed that rules written for one set of document titles and labels did not carry over to new wordings.
Phase 13 adds a second step that works by meaning instead of exact words, using the local embedding model the
assistant already runs (bge-small, on the IHSA server; nothing is sent to another service):

- **Document type by similarity.** When the rules leave a document UNRECOGNIZED, its heading, label names and
  sentences (with names, IDs, dates and amounts removed) are compared with 58 labelled example documents and a
  short description of each type. A "not a health document" group competes with the ten types.
- **Field labels by meaning.** When no rule finds a field, labelled lines that no rule used are compared with a
  one-line description of each field ("the date the specimen or sample was collected or drawn"). A value is taken
  only if it has the field's shape (a date, a name, a 10-digit NPI...).

On the new held-out set `final_v4`, where every title and most labels are worded in ways the system had never
seen, document classification went from **1/16 to 10/16** and field F1 from **0 to 0.735**, with field precision
**0.923**. Checklist item accuracy went from **17.5% to 62.5%**, but overall readiness status stayed at **3/7**.
Most remaining checklist misses are one field, the provider NPI, which the new step does not find under the
labels used in this set (§5).

## 2. Order of work

1. **Freeze `final_v4` first** (commit `9c6e58e`, pushed before any change): 17 uploads, 4 packet-only
   documents, 7 readiness packets. Every title differs from earlier sets; claim support letter, medical report and
   insurance form are tested for the first time; two non-health decoys must stay UNRECOGNIZED.
2. **Pre-change baseline** on `final_v4` with the frozen commit. Its scores were not opened until the change and
   the after run were finished.
3. **Development** on `final_v1`, `final_v2`, `final_v3` and the sample PDFs only (§4). `final_v4` was not read.
4. **After run** on `final_v4`. The first attempt crashed (§6) and is kept as
   `final_benchmark_p13_after_crashed.json`. After a fix that does not touch classification or extraction, the run
   was repeated once on a fresh database. That second run is the one reported.

## 3. What changed

| Part | Change | Where |
|---|---|---|
| Classifier | Rules first, unchanged. Only when they return UNRECOGNIZED for a readable page with no conflicting titles is the similarity step asked. Its result is accepted when the nearest type is at least 0.70 similar, leads the next type by 0.02, is not the "not a health document" group, and the page has some health content (a member number or a health word). Otherwise the document stays UNRECOGNIZED and goes to a person, as before. Confidence of a similarity result is capped at 0.85 (rules give up to 0.95). The signals name the nearest example, e.g. "similarity: similar to final_v1:D-05 (0.83); next REFERRAL_LETTER (0.77)". | `app/documents/classifier.py` (version 3.0), `app/documents/similarity.py` |
| Examples | 58 first pages from the development sets and sample PDFs; the 4 earlier decoys form the "not a health document" group together with 8 one-line descriptions (utility bill, receipt, lease notice...). Built by a script; held-out sets are never read. | `data/documents/classifier_examples.json`, `scripts/build_classifier_examples.py` |
| Field labels | For fields no rule found: a labelled line feeds a field only if that field is the label's best match among **all** fields of the type (including those already found, so "Ordering provider name" cannot feed the NPI), the similarity is at least 0.65 and leads the next field by 0.03, and the value has the field's shape. Each line feeds one field. Rule matches are never replaced. | `app/documents/fields.py` (pipeline 8.0.0) |
| Provenance | Such values are stored with engine `LABEL_MEANING` and a lower field confidence (base 0.7 instead of 0.95), so they are more likely to go to the review queue. The documents page says "found next to a label with the same meaning; please check". | migration `0011`, `app/models/document.py`, `frontend/src/pages/DocumentsPage.tsx` |
| Failure handling | If the embedding model is missing or fails, the rule result is kept and the analysis finishes. In tests (hash embedder) the step is off. | `classifier.py`, `fields.py` |
| Harness | The security section now makes its own successful claim lookup, so the audit check (SEC-09) no longer depends on the agent section being part of the run (§6). | `scripts/benchmark_final.py` |

## 4. How the settings were chosen (development data only)

All numbers in this section are on development data, so they show fit, not generalisation.

- **Representation.** Leave-one-out nearest example over the 61 development documents: whole page text 51/61
  correct; heading + label names + sentences with values removed 55/61. The second was kept.
- **Thresholds.** With type descriptions and the "not a health document" group added, leave-one-out accuracy was
  56–57/61 for every similarity bar from 0.68 to 0.74 and every margin from 0 to 0.03. 0.70 / 0.02 were chosen
  from the middle of that range, not the best point.
- **Rules plus similarity**, leave-one-out over the 34 development uploads: rules alone 27/34, rules then
  similarity 33/34. The remaining miss (final_v3 F-07, a bill) was 0.69 similar, just under the bar.
- **Field labels.** Over 170 labelled lines whose value is a known field: at 0.80 similarity alone, 110 right
  labels passed and 7 wrong ones; at 0.78, 31 wrong. Adding the "best field must lead by 0.03" rule allowed a
  lower bar (0.65) with no wrong values. Field F1 on `final_v3` went from 0.904 (rules) to 0.976; on
  `final_v1` and `final_v2` nothing changed (no wrong values added).

## 5. Held-out result (`final_v4`)

Same harness, settings and seed for both runs; fresh database each. Before: commit `9c6e58e`. After: `9c6e58e`
plus the uncommitted Phase 13 changes under `app/` (the harness records this).

| Metric | Before | After |
|---|---|---|
| Classification accuracy | 1/16 (6.2%) | 10/16 (62.5%) |
| Field precision / recall / F1 (exact match) | 0.0 / 0.0 / n/a | 0.923 / 0.610 / 0.735 |
| Page reference correct (matched fields) | n/a | 36/36 |
| Near-duplicate / exact duplicate detected | 1/1, 1/1 | 1/1, 1/1 |
| Analysis time p50 / p95 (ms) | 33 / 3,002 | 88 / 5,343 |
| Checklist item accuracy | 7/40 (17.5%) | 25/40 (62.5%) |
| Missing-item recall / precision | 0/3, 0/24 | 2/3, 2/13 |
| Manual-review routing | 7/9 | 7/9 |
| Planted contradiction detected | 0/1 | 0/1 |
| Evidence value and page correct | n/a | 21/21 |
| Overall readiness status correct | 3/7 | 3/7 |
| Security checks | 11/12 | 11/12 |

Field confidence: of 39 stored values, the 27 at 0.8–1.0 were 96.3% correct and the 12 at 0.5–0.8 were 83.3%
correct.

**Still wrong (reported, not tuned: `final_v4` is now spent for Phase 13):**

- **Classification, 6 misses.** "Consultation Request" referral (G-03) and "Patient Account Detail" bill (G-07)
  and "Out-of-Pocket Expense Refund Request" insurance form (G-13) stayed UNRECOGNIZED (they go to a person). A
  cardiology follow-up note with an "Impression:" line (G-06) was typed as a referral, and a radiology
  interpretation (G-11) as a clinical note: wrong types, not refusals. The car service invoice decoy (G-14) was
  typed as an itemized bill **by the existing rules**, before and after; the new step was not asked. The garden
  notice decoy (G-15) stayed UNRECOGNIZED.
- **Fields.** The NPI was missed on both PA forms ("Surgeon identifier" and similar labels did not clear the
  bar). Wrong values: 3, all on wrongly typed documents (G-11, G-14).
- **Readiness.** The NPI miss makes the NPI item MISSING in 5 of 7 packets, so overall status did not improve.
  The planted member-number contradiction (S-07) was not found because its second document is G-03's wording
  and stayed UNRECOGNIZED.
- **Time.** The first similarity call loads the model (about 2.6 s); later calls add tens of milliseconds.

## 6. Problems found during the run

- **First after run crashed.** Values found by label meaning were stored with engine `LABEL_MEANING`, which the
  database's check constraint did not allow; 9 of 16 analyses failed after retries. Unit tests had not caught it
  because they run without the embedding model. Fixed with migration `0011` and an API test that stores such a
  value through the database. The crashed run is kept, not scored.
- **SEC-09 (audit log) failed in both runs** for the same reason: only the agent section made a successful claim
  lookup, and Phase 13 runs skip that section. Earlier full runs passed it. The harness now makes its own lookup.
  The 11/12 above is from before that change, in both columns.

## 7. Regression on the development sets

Run after the change with sections documents and readiness. These sets supplied the examples, so they are
in-sample: the result only shows that nothing that worked before broke.

| Set | Compared with | Classification | Field F1 | Checklist items | Overall status |
|---|---|---|---|---|---|
| `final_v1` | after Phase 11 | 14/14 → 14/14 | 1.0 → 1.0 | 53/53 → 53/53 | 9/9 → 9/9 |
| `final_v2` | after Phase 11 | 11/11 → 11/11 | 1.0 → 1.0 | 29/29 → 29/29 | 5/5 → 5/5 |
| `final_v3` | after Phase 11 (then held out) | 5/13 → 13/13 | 0.432 → 0.964 | 12/34 → 33/34 | 3/6 → 5/6 |

No regression on `final_v1` or `final_v2`. The `final_v3` gain is in-sample (its documents are among the
examples) and is not evidence of generalisation; `final_v4` (§5) is. Comparisons:
`phase13_regression_v1.md`, `phase13_regression_v2.md`, `phase13_regression_v3.md`.

## 8. Limits

- Small sets: one document moves classification on `final_v4` by about 6 points.
- `final_v4` was written by the same author who built the change, on the same day, knowing that new wordings were
  the problem. A set written by someone else would be a stronger test.
- The examples are synthetic and few (58). Real documents look different; the thresholds would need to be checked
  again on real, de-identified data under an approved design.
- The model compares meaning, so a document that talks about health in an unusual layout can still be mistyped
  (G-06, G-11). Wrong types are more harmful than UNRECOGNIZED, because UNRECOGNIZED goes to a person.
- The system never approves or denies anything: a checklist is evidence for a person to review.

## 9. Tests

- `tests/unit/test_phase13_similarity.py` (24 tests): representation, health gate, acceptance and refusal rules,
  rules-first order, failure fallback, label matching rules, caching, a meaning for every schema field.
- `tests/api/test_ihsa2_phase13_classification.py` (2 tests): a similarity result and a `LABEL_MEANING` field go
  through the API and the database; without the model the same document stays UNRECOGNIZED.
- `tests/integration/test_migrations.py`: head is `0011`.
