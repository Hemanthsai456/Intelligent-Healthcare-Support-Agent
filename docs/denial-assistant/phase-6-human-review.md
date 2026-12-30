# Denial Explanation Assistant, Phase 6: human review

When a denial notice is unclear, a person can now review it from beginning to end. The customer asks for help, a support agent takes
the case, compares the notice with what was read from it, corrects and explains it, and the customer sees what the person found.

**What an agent can't do:** change the insurer's decision, the uploaded document or the values that were read from it. IHSA has no
function for approving, reversing or appealing a denial.

Related: [security audit](phase-6-security-audit.md), [security evaluation](phase-6-security-evaluation.md). All data is synthetic.

## 1. How it fits in

```mermaid
flowchart LR
  C[Customer asks for a person] --> K[Support case, existing]
  K --> Q[Review queue]
  Q -->|agent takes it| W[Review workspace]
  W --> E[(denial_review_entries<br/>append-only)]
  W -->|asks for something| C
  W -->|all points settled| R[Resolved]
  W -->|passes it on| X[Escalated] -->|administrator assigns| W
  E --> V[Customer: Checked by a person]
  K --> A[(Audit log)]
  W --> A
```

| Reused | Extended | New |
|---|---|---|
| Support cases, their history, assignment and version check; page text viewer; explanation checks; audit log | Case statuses (`ESCALATED`), staff-only notes, reason chosen by the customer | Table `denial_review_entries` (migration `0016`), `denial_review_service`, 5 API routes, "Denial reviews" page, review workspace, result for the customer |

## 2. When a person is needed

The server works this out from the stored notice, evidence and explanation. The agent sees the reasons in the queue.

| Reason | Comes from |
|---|---|
| The reason is missing or unclear | Extraction, or the customer |
| The document couldn't be read reliably | Extraction, or the customer |
| Details contradict each other | Extraction and evidence |
| No policy found; policy rules conflict; evidence out of date | Evidence from Phase 3 |
| Part of the explanation failed its checks | Checks from Phase 4 |
| A translation was worded by the language model | Phase 4 |
| The customer disputes the reason, asks for a person, or asks for a decision or professional advice | The customer |

IHSA **recommends** a person automatically. It creates the case only when the customer agrees, because the case lets an agent read the document.

## 3. Statuses

The support cases already had statuses, so these were kept.

| Asked for | In IHSA |
|---|---|
| Pending review | `OPEN` |
| Assigned | `ASSIGNED` |
| In review | `IN_PROGRESS` |
| More information required | `AWAITING_USER` |
| Resolved | `RESOLVED` |
| Escalated | `ESCALATED` (new) |

## 4. What an agent can do

Only the assigned agent, and only while the case is in progress.

| Action | Rule | Stored |
|---|---|---|
| Confirm a value | A reason is needed when values contradict each other | Value, agent, time |
| Correct a value | Needs the page and the words printed there. The server looks for these words on that page, and the new value must appear in them | Original value, new value, reason, page, quote, agent, time |
| Say it isn't in the notice | Needs a reason | The same |
| Ask the customer | 1 to 10 documents or pieces of information | The request; the case waits |
| Explain | No promise, verdict, or medical, legal or payment advice. A number or date that no source contains must be confirmed by the agent | Text, language, agent, time. Shown as "Written by a person" |
| Resolve | Refused until every open point is reviewed and an explanation exists | Resolution |
| Escalate | Needs a reason, which only staff can see. The agent loses access at once; an administrator assigns someone else | Reason |

- The denial reason and the decision can be corrected only to words that are printed in the notice.
- On a scan, the server can't find the words by itself. The correction is then marked as read by the agent.
- If two people work on the same case, the second save is refused and nothing is overwritten.
- A corrected value doesn't change the automatic explanation. Both are shown.
- Entries can't be changed or deleted one by one, not even in the database. They are deleted together with the notice.

## 5. The queue

Each row has the case and its status, a short notice reference, member reference, type of denial, reason in the notice, why a person is needed, how
well the notice was read, evidence and explanation status, agent, created and last updated. Oldest first.

Before an agent takes a case, the member number is masked and the text of the notice isn't sent at all. The same holds for
administrators. **No priority is shown**, because no business rule defines one.

## 6. API

| Request | Who | Purpose |
|---|---|---|
| `GET /api/v1/denial-reviews?scope=queue\|assigned\|all` | Agent; `all` for administrators | The queue |
| `GET /api/v1/denials/{id}/review` | Owner, assigned agent | Findings, requests, explanations, open points |
| `POST /api/v1/denials/{id}/review/fields` | Assigned agent | Confirm, correct, not in the notice |
| `POST /api/v1/denials/{id}/review/information-request` | Assigned agent | Ask the customer |
| `POST /api/v1/denials/{id}/review/explanation` | Assigned agent | Explanation by a person |

Assigning, resolving, escalating and notes use the existing `PATCH /api/v1/support-cases/{id}`.

## 7. Screens

| | |
|---|---|
| ![Queue](screenshots/32-review-queue.png) | ![Correction](screenshots/33-review-correction.png) |
| Queue: the notice's text is held back | Correcting a date, with the original page beside it |
| ![Ready](screenshots/34-review-ready.png) | ![Customer](screenshots/35-member-result.png) |
| Everything reviewed | What the customer sees |
| ![Telugu](screenshots/36-member-result-telugu.png) | ![Administrator](screenshots/37-admin-queue.png) |
| The customer's view in Telugu | Administrator: no content |
| ![Phone](screenshots/38-queue-phone.png) | |
| Queue on a phone | |

## 8. Known limits

- The agent's screens are in English. The customer's labels are in English, Telugu and Hindi; no native speaker has checked the new ones.
- What the agent writes isn't translated.
- The customer answers a request with a note in the case. A new document is uploaded separately and isn't linked to the case automatically.
- The check for promises and advice looks for known wordings. A person can still phrase something unsuitable in another way.
- The number check is strict. Even "page 1" in an agent's explanation has to be confirmed.
- The queue has no filter or search. The general case queue has both.
- A customer can't delete a document at once while a case relies on it. It is deleted 30 days after the case is closed.
