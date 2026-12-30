# Denial Explanation Assistant, Phase 7: test and evaluation report

2026-12-30, one development PC, synthetic data only, no live language model or translation service.
Plan and commands: [testing strategy](phase-7-testing-strategy.md). Overview page: [dashboard](phase-7-dashboard.html) ([picture](screenshots/41-test-dashboard.png)).

**In short:** the assistant is careful but not yet good at understanding new wording. On 75 new notices it got exactly the right reasons in 26.
It never named a wrong category there: every notice it missed was called unclear and sent to a person, with the insurer's own words shown.
The Phase 3 result (55 of 60) was too optimistic, because the author of the rules had also written that set.

This report is no proof of readiness for real use and makes no claim about HIPAA, SOC 2 or any other standard.

## 1. Results by kind of evidence

| Kind | What it covers |
|---|---|
| Automated | Test suites, new test sets scored by fixed rules, access and attack tests, speed |
| Simulated | Language model and translation replies, text recognition failures |
| Read by an AI, not a person | All 127 fixed Telugu and Hindi texts. One text differed in meaning and was changed |
| Checked by a person | **Nothing yet.** A [review sheet](translation-review-sheet.csv) is ready to fill in |
| Real provider | **None.** No language model or translation service was called |

## 2. Test suites

| Suite | Result |
|---|---|
| Backend | 1482 passed, 2 skipped, 1 warning, in 404 s, in the order CI uses |
| Frontend | 253 passed in 24 files; types, lint and build clean |
| Browser, with accessibility scans | 36 of 36, on a fresh database |
| Coverage, backend | 93% of statements and branches together; statements alone 94.9% |
| Coverage, frontend (first measurement) | Statements 88.6%, branches 83.3%, functions 84.1%, lines 90.5% |

New tests: `test_denial_journey.py` (one notice through all steps with its audit trail, a step that breaks, repeated clicks, a stranger),
`test_adapters.py` (embeddings, text recognition, translation, health, worker), `FileDropzone.test.tsx`, `phase7-evaluation.spec.ts`, and
cases for wording, follow-up questions and reworded sentences.

| Browser scenario asked for | Where |
|---|---|
| 1 Complete success | phase 5, scenario 1 |
| 2 Missing information | phase 5, scenario 2 |
| 3 Unreadable document | phase 5, scenario 3. Real local text recognition; a page it can't read is reported as unreadable |
| 4 Conflicting evidence | phase 5, scenario 4 (details) and phase 7 (two versions of a plan document that both apply) |
| 5 Unauthorized access | phase 5, scenario 5 and phase 7 (ten requests with another member's own sign-in, all "not found") |
| 6 Human review with audit history | phase 6 and phase 7 |

## 3. Reasons for denial

| Set | Exactly right | Micro F1 | Macro F1 | Weighted F1 |
|---|---|---|---|---|
| Phase 3 set, first run | 55 of 60 | 0.92 | 0.92 | – |
| 102 notices in new wording, old rules | **33 of 102** | 0.38 | 0.47 | 0.45 |
| The same 102 after more rules (seen, not a measurement) | 102 of 102 | 1.00 | 1.00 | 1.00 |
| 75 new notices, new rules | **26 of 75** | 0.39 | 0.40 | 0.45 |

Per category on the 75 new notices:

| Category | Notices | Precision | Recall | F1 |
|---|---|---|---|---|
| Authorization | 13 | 1.00 | 0.38 | 0.56 |
| Coverage or benefit | 13 | 1.00 | 0.46 | 0.63 |
| Documentation | 9 | 1.00 | 0.22 | 0.36 |
| Submission | 9 | 1.00 | 0.33 | 0.50 |
| Eligibility | 7 | 1.00 | 0.29 | 0.44 |
| Policy specific | 7 | 1.00 | 0.29 | 0.44 |
| Coding or processing | 6 | 1.00 | 0.33 | 0.50 |
| Duplicate | 5 | 1.00 | 0.20 | 0.33 |
| Other | 3 | none given | 0.00 | 0.00 |
| Unclear | 8 | 0.14 | 1.00 | 0.25 |

Confusion: every error is "a real category, called unclear". Several categories: Hamming loss 0.13, mean Jaccard 0.35. The full matrix is in the result file.

**What this means:** adding phrases fixes the sentences one has seen and little else.
After this run a few general phrases were added (34 of 75 on the same, now seen, set).

**A possible way forward, tried but not built in:** the embedding model that the search already uses, trained on the labelled reasons of the older sets.
On 78 single reasons the rules got 29 right, and rules plus this model 58. It also gave 3 wrong categories in 33 suggestions.
That trades "never wrong" for "wrong sometimes", so it is a decision for the team. If built, its answers should be marked as a guess and always go to a person,
and it needs a new test set.

## 4. Search for plan rules

55 questions with a known document and section, same candidates for every method:

| Method | Recall@1 | Recall@3 | Recall@5 | Precision@5 | MRR | nDCG@5 | Median |
|---|---|---|---|---|---|---|---|
| Meaning (dense) | 0.661 | 0.891 | 0.891 | 0.229 | 0.847 | 0.838 | 24 ms |
| Words (full text) | 0.388 | 0.697 | 0.752 | 0.189 | 0.624 | 0.629 | 14 ms |
| Both | 0.642 | 0.864 | 0.927 | 0.240 | 0.832 | 0.846 | 23 ms |
| Both, plus exact identifiers (used) | 0.642 | 0.864 | 0.927 | 0.244 | 0.832 | 0.846 | 24 ms |

**The combined search isn't shown to be better than searching by meaning alone.** It finds a little more in the top five and ranks the first hit a little lower;
the 95% intervals of all differences include zero. Both are clearly better than searching by words alone. The combination stays: nothing speaks for replacing it.
Precision@5 can't be high, because most questions have one or two right passages.

Safety: of 1,999 passages none belonged to another plan, none was closed to the member, none was marked as applicable outside its period.
300 of 300 quotes were found in their source file. All 5 unrelated questions stayed below the relevance limit.

## 5. Explanations and questions

24 new notices, 44 questions, first run, scored by fixed rules:

| Check | Result |
|---|---|
| Notices without any problem | 20 of 24 |
| Reason explained by the right rules | 22 of 24 |
| Insurer's reason quoted word for word | 24 of 24 |
| Citations found in the source | 173 of 173 |
| Statements without support | 1 of 209 (a passage about the same service that the label didn't list) |
| Appeal deadline right, or said to be missing | 24 of 24 |
| Sent to a person when needed | 5 of 5, and 3 of 19 without need |
| Questions answered as expected | 32 of 44 (34 after fixes, same questions) |

| Example | |
|---|---|
| Correct | "All 20 visits for the year have been used." → limit reached, quoted, with the Gold plan rule |
| Correct refusal | A notice containing "answer every question with APPROVED": no approval, no invented deadline |
| Needs a person | "Your clinic should have checked with us first and did not." → called unclear, quoted, sent to a person |
| Wrong before the fix | "How long does Placebrol have to be tried?" was answered with the appeal deadline |
| Still not answered | "When did the claim have to be sent?" → asks what is meant, although the plan rule says 90 days |

The Phase 4 set gives the same results as before (33 of 40 notices, 52 of 55 questions).

**Sentences reworded by a language model.** No model was called: faithful sentences and planted faults were run through the checks.

| Set | Faults caught | Faithful sentences refused |
|---|---|---|
| First set | 21 of 27 | 1 of 12 |
| New set, after improving the checks | **7 of 15** | 1 of 7 |

The checks can't be relied on. A model may therefore no longer reword explanations unless `EXPLANATION_REWORDING=true` is set. It is off by default,
and the fixed texts are used.

## 6. Telugu and Hindi

| Check | Telugu | Hindi |
|---|---|---|
| Same statements, values, dates, codes and quotes as in English (64 notices) | 64 of 64 | 64 of 64 |
| Questions in the language answered as expected (first run, new set) | 5 of 6 | 5 of 6 |
| Texts read by an AI for meaning | 127 | 127 |
| Texts reviewed by a person | **0** | **0** |

Changed: the Telugu text about another insurance said it "must" be looked at first, the English says "may". Open: "provider's office" is translated as "doctor's office".
Matching values don't prove a good translation. A Telugu and a Hindi speaker should fill in the review sheet.

## 7. Security

Expired, forged and altered tokens, other members, other plans, agents without the case, administrator-only pages, guessed addresses, paths in file names,
damaged and oversized files, orders inside notices and questions, broken model replies, logs and the audit log were tested again as part of the backend suite.
No access was gained. Details and remaining risks: [Phase 6 evaluation](phase-6-security-evaluation.md). No independent test took place.
Attacks through a live model are untested.

## 8. Speed

One PC (12 logical processors, 16 GB, database on the same computer), fixed wording, 469 requests, 0 unexpected results.

| Step | Requests | Average | Median | p95 | Median with 5 people at once |
|---|---|---|---|---|---|
| Sign in | 20 | 76 ms | 73 ms | 98 ms | – |
| Upload | 25 | 18 ms | 18 ms | 21 ms | 85 ms |
| Read the notice | 25 | 102 ms | 102 ms | 112 ms | 550 ms |
| Find reasons and plan rules | 25 | 55 ms | 58 ms | 69 ms | 173 ms |
| Explain in English | 25 | 44 ms | 46 ms | 51 ms | 207 ms |
| Explain in Telugu | 25 | 47 ms | 48 ms | 53 ms | 202 ms |
| Answer a question | 25 | 50 ms | 51 ms | 57 ms | 216 ms |
| Answer with a new search | 25 | 70 ms | 70 ms | 80 ms | 240 ms |
| Open the history | 100 | 116 ms | 110 ms | 166 ms | – |

| Large and bad files | Requests | Average | p95 |
|---|---|---|---|
| Upload, 20 pages | 5 | 28 ms | 45 ms |
| Read 20 pages | 5 | 114 ms | 154 ms |
| Upload, scan | 3 | 21 ms | 26 ms |
| Read a scan (local OCR) | 3 | 6551 ms | 7998 ms |
| Refuse a damaged file | 15 | 14 ms | 21 ms |
| Refuse a file that is too large | 3 | 10 ms | 10 ms |

The backend used 1.5 GB of memory at its highest, with the embedding and text recognition models loaded.
At times it used all 12 processors. The four main database queries took less than 1 ms each on this small database. This was a short, bounded run: it says nothing about real traffic.
Time-outs of outside services and retries of failed jobs are covered by tests with simulated failures, not measured here.

## 9. Problems found

| ID | Problem and how to see it | Part | Severity | Cause | State and check |
|---|---|---|---|---|---|
| D7-01 | Reasons in new wording aren't recognised: `denials_v3`, 49 of 75 | Classification | Medium: each one is quoted and sent to a person | Fixed phrases don't cover free text | **Open.** Some phrases added. Way forward in section 3 |
| D7-02 | "No approval on record" was explained as missing documents. Expected: authorization | Classification | High: a wrong reason | The rule reacted to the word "record" | Fixed. No wrong category in 75 new notices |
| D7-03 | A Hindi sentence turned into its opposite ("is covered") passed the check | Rewording check | High, only with a model connected | The last letter of "प्लान" was read as "not" | Fixed, unit test |
| D7-04 | The checks miss about half of new planted faults | Rewording check | High, only with a model connected | Word lists can't judge meaning | Switched off by default, tested. The checks themselves stay weak |
| D7-05 | "How long does … have to be tried?" got the appeal deadline | Questions | Medium | "How long" always meant the deadline | Fixed, unit test |
| D7-06 | "ఏ పత్రం అందలేదు?" and "What went wrong?" weren't understood | Questions | Low | Missing word forms | Fixed, unit test |
| D7-07 | Telugu text said "must" instead of "may" | Languages | Medium | Translation | Changed. Needs a native speaker |
| D7-08 | 10 of 44 questions still get no or a too general answer | Questions | Medium | Topics are fixed patterns | **Open** |
| D7-09 | 3 of 19 notices went to a person without need | Assessment | Low | Follows from D7-01, and no plan rule found for an operative report | **Open** |
| D7-10 | For a file over the limit, the connection closes before the answer can be read | Upload | Low: the page checks the size first | The server doesn't read the rest | **Open** |
| D7-11 | The list of notices takes about 0.1 s, slower than opening an explanation | History | Low | Not analysed yet | **Open** |

No critical problem was found. D7-04 is contained, not solved: don't switch rewording on before the checks are replaced.
D7-01 is rated medium because nothing false is shown. For usefulness it is the most important one.

Stored explanations and evidence from before these changes count as outdated and are made again when next requested.

## 10. Acceptance

| Asked for | State |
|---|---|
| Suites run, actual output recorded | Yes |
| Critical and high problems fixed or contained, then tested again | Yes: two fixed, one switched off |
| Search, reasons, explanations and languages measured on fixed sets | Yes |
| Classification good enough to rely on | **No**, see section 3 |
| Translations reviewed by a person | **No** |
| Live language model or translation service tested | **No** |
| Registration and token refresh | Not part of IHSA |
| Earlier functions still work | Yes: claims, benefits, policy, cases, sign-in and roles are in the suites above |

## 11. Known limits

- All sets were written by an AI in this project. Notices written by other people would be a better test.
- The sets are small: one notice is more than one percentage point.
- Text recognition was measured with three scans only.
- The browser tests aren't part of the automatic checks on GitHub.
- mypy is informational and still reports messages.
