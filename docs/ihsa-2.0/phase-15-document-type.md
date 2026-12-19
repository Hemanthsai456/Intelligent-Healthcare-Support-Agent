# IHSA 2.0 Phase 15: document type under new titles

**Run date:** 2026-12-19 (UTC) · **Protocol:** `backend/scripts/benchmark_final.py` ·
**Held-out data:** `backend/data/evaluation/final_v6` (frozen before any change, SHA-256 in its README) ·
**Raw results:** `backend/data/evaluation/results/final_benchmark_p15_{before,after}.json`, `phase15_comparison.md`,
regression runs `final_benchmark_p15_dev_v{1..5}.json` and `phase15_regression_v{1..5}.md`

All data is synthetic. These numbers describe behaviour on small synthetic sets written by the project team. They
are not clinical, real-world or production accuracy, and they do not certify anything.

## 1. Summary

Phase 14 showed that readiness under new wordings was limited by document type: request forms and referrals
under new titles were left UNRECOGNIZED, a narrative note was typed as a referral, and a request form was typed
as a clinical note by a rule. Phase 15 makes three changes:

- **Rule labels may run on, but not into an identifier.** "Total due:" still counts as the bill label "total",
  but "Plan member:" no longer counts as the note label "Plan:" and "Clinician NPI:" no longer counts as
  "Clinician:". That pair of generic words is what made the request form `final_v5` P-03 a clinical note.
- **Name lines are left out of the similarity comparison.** A short line after the heading in which every word
  is capitalised (a clinic, a signature, an address) says who wrote the page, not what kind of page it is.
  Before, two pages from one clinic looked alike because of it.
- **The heading is compared on its own too.** A type's similarity score is now (page + 0.5 × heading) / 1.5,
  because the title ("…Request", "…Visit", "…Report") carries most of the type.

The examples now include `final_v4` and `final_v5` (spent in Phases 13 and 14): 98 examples instead of 58.

**The decisive test was on development data, not on the held-out set** (§4). Leave-one-set-out (each set
classified with examples from the other sets only), these changes took `final_v4` + `final_v5` from 31/40
correct with 5 wrong types to 34/40 correct with **no wrong type**. On the held-out set `final_v6` the
difference is small, because the set turned out too easy for this change (§5): accuracy stayed at 18/19,
**wrong types went from 1 to 0**, and readiness was already 8/8 before and stayed 8/8.

## 2. Order of work

1. **Freeze `final_v6` first** (commit `a50a339`, pushed before any change): 20 uploads covering all ten types,
   4 packet-only documents, 8 readiness packets; every title new, most labels standard.
2. **Pre-change baseline** on `final_v6`, run from a clean git worktree of `a50a339` (`prepare --source`). A
   first baseline was discarded unread, because `similarity.py` was edited while it was running and that module
   is imported on first use; the harness would not have noticed.
3. **Development** on `final_v1`–`final_v5` only (§4).
4. **After run** on `final_v6`, once, on a fresh database. No server errors.

## 3. What changed

| Part | Change | Where |
|---|---|---|
| Rule labels | `_has_label`: a category label may be followed by up to 30 characters before the colon, unless those contain an identifier word (member, NPI, ID, identifier, number, no, code, account). | `app/documents/classifier.py` (version 3.2) |
| Similarity text | `shape()` drops lines after the heading that are short (≤ 8 words), have no colon and in which every word is capitalised (with "of", "and", "the", "for" allowed). | `app/documents/similarity.py` |
| Heading | `heading()` (first non-empty line) is embedded for the page and for every example and description; per type the best heading similarity is combined with the best page similarity, weight `HEADING_WEIGHT = 0.5`. Thresholds unchanged (0.70, margin 0.02). | `app/documents/similarity.py` |
| Examples | `final_v4` and `final_v5` added (98 examples). `final_v6` is never read. | `scripts/build_classifier_examples.py`, `data/documents/classifier_examples.json` |

## 4. How the settings were chosen (development data only)

Leave-one-set-out: every document of `final_v4` and `final_v5` classified by the full pipeline (rules, then
similarity) with examples from the other development sets and the samples only. `final_v1`–`final_v3` are typed
by rules and stayed 46/46 in every step.

| Step (cumulative) | `final_v4` + `final_v5` correct | Wrong types |
|---|---|---|
| Phase 14 code, examples from the other sets | 31/40 | 5 |
| + name lines dropped | 32/40 | 3 |
| + identifier words end a rule label | 33/40 | 2 |
| + heading weight 0.5 | 34/40 | 0 |

Heading weights tried: 0 → 33/40 with 2 wrong types; 0.25 → 34/40, 1 wrong; 0.5 → 34/40, 0 wrong; 1.0 → 34/40,
0 wrong. 0.5 was kept, the smaller of the two with no wrong type.

The six that are still missed (G-03, G-06, G-07, G-13, N-04 on `final_v4`; H-06 on `final_v5`) are all
"too close to call", so they go to a person. Before, three of these were wrong types.

With all five sets as examples (in-sample, so it shows fit only), the offline check gets 74/74 types, field
precision 1.0, and 35/36 overall readiness statuses across the five sets.

## 5. Held-out result (`final_v6`)

Same harness, settings and seed for both runs; fresh database each. Before: commit `a50a339` from a clean
worktree. After: `a50a339` plus the uncommitted Phase 15 changes under `app/` and the rebuilt examples.

| Metric | Before | After |
|---|---|---|
| Classification accuracy | 18/19 (94.7%) | 18/19 (94.7%) |
| Wrong types (not UNRECOGNIZED) | 1 | 0 |
| Field precision / recall / F1 (exact match) | 0.986 / 0.972 / 0.979 | 1.0 / 0.958 / 0.979 |
| Page reference correct (matched fields) | 70/70 | 69/69 |
| Exact duplicate detected | 1/1 | 1/1 |
| Analysis time p50 / p95 (ms) | 39 / 2,064 | 42 / 3,738 |
| Checklist item accuracy | 45/45 | 45/45 |
| Missing-item recall / precision | 3/3, 3/3 | 3/3, 3/3 |
| Manual-review routing | 9/9 | 9/9 |
| Overall readiness status correct | 8/8 | 8/8 |
| Security checks | 12/12 | 12/12 |

What changed:

- **J-10 "Echocardiogram Report"**: typed as a lab report before (a wrong type, with a wrong "ordering provider"
  value), and as a medical report after.
- **J-17 "Coordination of Benefits Questionnaire"** (insurance form): typed correctly before, UNRECOGNIZED after
  ("too close to call" between bill and insurance form), so it now goes to a person. Its three fields are
  therefore missed, which is the drop in field recall.

**Why the held-out set shows so little.** `final_v6` uses mostly standard field labels, so that fields would not
hide the effect of type. But the rules type a document from its labels too: with the new code, 18 of its 23
documents with text get their type from the rules, and only 4 reach the similarity step this phase changed. The hard cases from Phases 13 and 14 (unfamiliar
labels and titles together) are not in this set. This is a design mistake in the set, reported rather than
fixed: `final_v6` is spent for Phase 15.

## 6. Regression on the development sets

Run after the change with sections documents and readiness, compared with the runs after Phase 14. All five sets
are now examples, so these runs are in-sample: they only show that nothing that worked before broke.

| Set | Classification | Field F1 | Checklist items | Overall status |
|---|---|---|---|---|
| `final_v1` | 14/14 → 14/14 | 1.0 → 1.0 | 53/53 → 53/53 | 9/9 → 9/9 |
| `final_v2` | 11/11 → 11/11 | 1.0 → 1.0 | 29/29 → 29/29 | 5/5 → 5/5 |
| `final_v3` | 13/13 → 13/13 | 1.0 → 1.0 | 34/34 → 34/34 | 6/6 → 6/6 |
| `final_v4` (examples now) | 11/16 → 16/16 | 0.819 → 0.974 | 34/40 → 40/40 | 6/7 → 7/7 |
| `final_v5` (examples now) | 12/16 → 16/16 | 0.833 → 0.931 | 49/57 → 56/57 | 6/10 → 9/10 |

No regression on `final_v1`–`final_v3`. The `final_v4` and `final_v5` gains are in-sample (their documents are
now examples) and are not evidence of generalisation; §4 is.

## 7. Limits

- The held-out set did not exercise the change (§5); the evidence that it helps is leave-one-set-out on
  development data, 40 documents. A held-out set with unfamiliar titles *and* labels, ideally written by someone
  other than the person building the change, is still needed.
- The name-line rule is a heuristic: a title-case line that is part of the content (for example a heading in the
  middle of a page) is also dropped from the comparison. It never changes the rules or the fields.
- More documents now go to a person instead of getting a type (J-17). That is the intended trade: UNRECOGNIZED
  goes to a person, a wrong type does not.
- Analysis p95 rose from 2.1 s to 3.7 s; the first similarity call loads the model, and each call now embeds two
  texts (page and heading).
- The system never approves or denies anything: a checklist is evidence for a person to review.

## 8. Tests

- `tests/unit/test_phase15_document_type.py` (6 tests): identifier words end a rule label (the P-03 case), labels
  that may still run on, name lines dropped after the heading, `heading()`, the heading breaking a tie, and the
  versions and unchanged thresholds.
- `tests/unit/test_phase13_similarity.py`: the "too close to call" test now uses a neutral heading, since the
  heading is compared too.
- `tests/unit/test_phase14_value_shape.py`: classifier version 3.2.
