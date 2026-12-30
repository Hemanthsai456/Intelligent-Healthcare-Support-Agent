# Denial Explanation Assistant, Phase 4: customer explanations

A customer can have a denial notice explained in English, Telugu or Hindi, open the source behind every statement, ask
questions about it and send it to a support person. IHSA doesn't decide whether a denial is right, doesn't give medical
or legal advice, and sends nothing to an insurer. All data is synthetic.

Built on [Phase 2](phase-2-intake-and-extraction.md) (what the notice states) and
[Phase 3](phase-3-classification-and-evidence.md) (the evidence package).

## 1. Audit: reused, extended, created

| Part | What was done |
|---|---|
| Evidence package, extraction, hybrid search, access checks, audit log, PII masking | Reused |
| Supervisor and trace | Extended: `denial_turn` runs a question about a notice as its own workflow |
| `conversation_sessions` / `conversation_messages` | Reused for questions; a session can belong to one notice (`denial_id`). These sessions don't appear in the general chat |
| Support cases | Reused: hand-off goes through the existing case workflow |
| Claude adapter | Extended with a JSON call. Optional |
| `denial_explanations` table (migration `0015`), fact builder, wording in 3 languages, checks, questions, API, screen, evaluation | New |

## 2. How it works

```mermaid
flowchart LR
  A[Access check] --> B[Notice details<br/>Phase 2] --> C[Evidence package<br/>Phase 3] --> D[Facts by fixed rules]
  D --> E[Fixed wording<br/>en, te, hi]
  E -. optional .-> F[Language model<br/>rewords] -.-> G
  E --> G[Checks: values, quotes,<br/>sources, safety] --> H[Stored explanation]
  H --> I[Questions] & J[Support case]
```

**Facts first.** `app/denials/explanation.py` decides by fixed rules which statements may be made. Nothing else can become
part of an explanation. Each statement carries what it rests on:

| Basis | Shown as | Meaning |
|---|---|---|
| `NOTICE` | Stated in the notice | With the page |
| `POLICY` | Stated in a plan document | Only a version that applied to the plan and date |
| `RECORD` | From your plan record | The member's own claim record |
| `INFERRED` | Worked out from several sources, not the insurer's words | For example the listed meaning of a code |
| `UNAVAILABLE` | Not available | Not found, or not readable |
| `NEEDS_VERIFICATION` | Needs checking | Conflicting, uncertain or typed in by the customer |
| `GUIDANCE` | (no label) | A safe general step, or a limit of this service |

**Seven parts.** What happened, why it was denied (the notice's own wording is shown apart), what it means for you, what
information is missing, what you can do next, important information, and the sources. An appeal deadline is only given
when the notice prints one. "Within 180 days" is quoted, never turned into a date.

**Languages.** The wording in each language is fixed text in `explanation_text.py`. Values, codes, dates and quotes are
never translated, and nothing is sent to a translation service.

**Language model (optional, off since Phase 7).** With `LLM_PROVIDER=anthropic` and `EXPLANATION_REWORDING=true`, the model may only reword some sentences. Warnings, dates, values,
conflicts and limits are never sent for rewording. Values are replaced by placeholders, and document text is sent apart as
untrusted data. A sentence that fails a check keeps the fixed wording. Without a model, or when it fails, everything still
works. Keep it off: the checks below missed 8 of 15 new planted faults ([Phase 7 report](phase-7-report.md)). **This was tested with a stand-in model only, not with a live provider.**

## 3. Checks after writing

| Check | What it finds |
|---|---|
| Source | A statement without a source, or with a source of the wrong kind |
| Quote | Words that aren't printed in the cited text. Text left out is marked with "…" |
| Value | A number, date, amount or code that the source doesn't print |
| Policy | A rule from a version that didn't apply, shown as if it did |
| Citation in the file | Each notice quote is looked up again in the stored PDF, each policy quote in the stored passages |
| Consistency | A stated reason that was dropped, or statements that contradict each other |
| Safety | Promises, predictions, decisions, medical advice, "you must pay" |
| Rewording | Lost "not", a new claim, a changed value, the wrong language |

A statement that fails is removed, the screen says so, and a person is recommended. If what is left would mislead, the
explanation says it can't explain the notice.

**Limits.** These checks compare words and values. They can't prove that a sentence is understood correctly, or that a rule
really was the one the insurer used. A scanned page is checked against the text that OCR read, not against the picture.

## 4. API (`/api/v1`)

| Route | Who | What |
|---|---|---|
| `POST /denials/{id}/explanation` | Owner | `{language, regenerate}`. Writes it (201), or returns the stored one if nothing changed (200) |
| `GET /denials/{id}/explanation?language=` | Owner, assigned agent | The latest one, with `is_current` |
| `POST /denials/{id}/explanation/questions` | Owner | `{message, client_message_id, language}`. The same id is never answered twice |
| `GET /denials/{id}/explanation/questions` | Owner | Earlier questions and answers |
| `POST /denials/{id}/explanation/escalate` | Owner | `{reason, note, include_conversation}`. Opens a support case (201), or returns the open one (200) |

Errors: `EXPLANATION_NOT_PREPARED` (404), `RATE_LIMITED` (429, `EXPLANATIONS_PER_HOUR`), and the errors of Phase 2 and 3. Someone else's
notice is always a 404. Question text and answers aren't written to logs or the audit log.

An answer has one of four types: `DOCUMENT_GROUNDED`, `CLARIFICATION`, `INSUFFICIENT_EVIDENCE` or `UNSUPPORTED_REQUEST`. Questions about
treatment, law, other people, the outcome of an appeal or IHSA's own instructions are not answered.

**When a person is recommended:** missing or unclear reason, conflicts, unreadable pages, no matching rule, outdated or
uncertain policy version, another member or plan, an uncertain deadline, or an incomplete search. A case is only reported
as created when the case workflow has created it.

## 5. Screen

| | |
|---|---|
| ![Explanation](screenshots/10-explanation.png) | ![Source on its page](screenshots/11-source-on-its-page.png) |
| Explanation with its parts and labels | A source opened, with the words marked on its page |
| ![Telugu](screenshots/12-telugu.png) | ![Hindi](screenshots/13-hindi.png) |
| Telugu | Hindi |
| ![Questions](screenshots/14-questions.png) | ![Ask a person](screenshots/15-ask-a-person.png) |
| Questions with sources | Sending it to a person |
| ![Agent](screenshots/16-agent-sees-explanation.png) | ![Phone](screenshots/17-explanation-phone.png) |
| What the support agent sees. Statements from the member's plan records are left out | A notice without a reason, on a phone |

The page viewer shows the text that was read from an uploaded notice, plus a protected download of the original. For a
plan document it shows the cited passage, not the whole page.

## 6. Evaluation

The set has 40 synthetic notices and 55 questions (43 English, 6 Telugu, 6 Hindi), with expected results written after the code was frozen. A
script compares each explanation and answer with those results, and looks up every quote again in the source files. It ran
with the real embedding model (`BAAI/bge-small-en-v1.5`) and no language model.

**This doesn't measure clinical, legal or insurance correctness.** The author of the system also wrote the notices and the expected results.

### First run (2026-12-29 UTC): the result to quote

| Measure | Result |
|---|---|
| Notices without any problem | 24 of 40 |
| Reason explained by the right rules (factual correctness) | 33 of 40 |
| Stated reasons quoted word for word | 40 of 41 |
| Citations found in the source files | 292 of 292 |
| Statements not supported by the expected sources | 6 of 335 (1.8%) |
| Values that the notice doesn't print, in 3 languages | 0 |
| Plan rule cited when there is one, and only then | 36 of 40 |
| All seven parts present / deadline handled correctly | 40 of 40 / 40 of 40 |
| Missing information found | 14 of 14, with 2 false alarms |
| Sent to a person when needed | 14 of 14, and 5 of 26 needlessly |
| Telugu and Hindi: same statements, values and quotes, right script | 40 of 40 each |
| Reading grade of the English (formula) | Median 3.5, highest 4.8 |
| Answers to questions | 42 of 55 (English 31 of 43, Telugu 5 of 6, Hindi 6 of 6) |
| Median time: explanation / question | 0.07 s / 0.05 s on the development PC |

The Telugu and Hindi row only shows that nothing was lost or changed. It says nothing about how good the language is.

### What went wrong in the first run

| Example | Result | Now |
|---|---|---|
| Unusual wording of a reason (7 notices) | Called "unclear"; 5 of them were sent to a person needlessly | Wording added to the rules |
| Two items that aren't next to each other in a list, quoted as if they were (2 notices) | A quote that isn't printed that way | "…" marks what is left out |
| "And what about code DN-09?" | Answered about the notice's own code | Says that the notice doesn't give that code |
| "How many therapy visits does the plan allow?" | Answered with the copay | Answers with the visit limit |
| "How do I ask them to look at it again?" | "I couldn't find an answer" | Recognised |
| "Did my clinic need permission first?" | "I couldn't find an answer" | **Still wrong** |

After these fixes the same set gives 33 of 40 notices and 52 of 55 answers, 302 of 302 citations, and nobody sent to a person
needlessly. **That is only a regression check**, because the errors had been seen. In the author's reading, the seven notices
that still differ have expected results that were too narrow. For example, XTST-003 cites a rule that does list the missing document. The
expected results were not changed. Files: [`backend/data/evaluation/explanations_v1/`](../../backend/data/evaluation/explanations_v1/README.md).

## 7. Tests

Run on 2026-12-30 on the development PC:

| Check | Result |
|---|---|
| Backend tests, one run in the order CI uses | 1,320 passed, 2 skipped |
| Backend tests split over 4 databases, for coverage | 1,317 passed, 1 skipped, 4 failed; coverage 94% |
| Frontend tests, type check, lint, build | 194 passed, all clean |
| Browser tests with accessibility checks | 15 of 15 |
| Phase 2 reading results on 120 documents | Identical to before |
| Phase 3 evaluation after the new reason wording | Same statuses: 24 of 24 (dev), 60 of 60 (test) |
| Database upgrade and downgrade, empty database | Passed |

The 4 failures were chat tests. In that split they ran right after another file that sends messages as the same user, and hit the
limit of 20 messages a minute. The file passes alone (25 of 25) and in the CI order.

Going back to before migration `0010` fails while a quarantined file is stored. That migration is older than this phase and wasn't
changed.

New tests: `tests/unit/test_denial_explanation.py`, `tests/api/test_denial_explanations.py`,
`src/pages/denial-explanation.test.tsx`, `e2e/phase4-explanations.spec.ts`. They cover the three languages, a model that is
unavailable or returns wrong text, instructions hidden in a notice, access by other people, and case creation.

## 8. Known limits

- **No native speaker or insurance specialist has reviewed the wording.** Telugu and Hindi were only checked automatically.
- **No live language model was used.** Its quality, cost and speed are not known.
- Reasons are recognised by patterns. Unusual wording is called "unclear" and sent to a person.
- Questions are matched to topics by patterns too. A question outside them gets a search of the plan documents, and often
  "I couldn't find an answer".
- Appeal instructions are only found under a heading. A sentence in the middle of a paragraph can be missed; the text then
  says that no section was found, not that there is no right to appeal.
- The rest of the denial page (buttons, extracted details) is in English. *Changed in [Phase 5](phase-5-customer-workflows.md).*
- The data has no link between providers and members, so a provider's notice is only checked against the plan it prints.
