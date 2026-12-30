# Denial Explanation Assistant, Phase 6: security evaluation

Results on 2026-12-30, on the development PC with real PostgreSQL, synthetic data and no live language model.

**This doesn't show that the application is completely secure.** These are the project's own tests. No independent penetration test
and no compliance assessment took place. IHSA makes no claim about HIPAA, SOC 2 or any other standard.

## 1. Results

| Area | What was tried | Result |
|---|---|---|
| Authentication | Forged, expired and altered tokens; a role written into a token; repeated wrong passwords; use after logging out | All refused. A block is audited once |
| Authorization | Every part of a notice as another member, a provider, an agent without the case and an administrator; the file, its text, its download link, explanation, questions, sources, comparison and review actions | No access. "Not found" or "Not allowed" |
| After the case | Agent's access once the case is escalated, closed or cancelled | Ends |
| Documents | Wrong type, damaged, too large, too many pages, path in the file name, a page that can't be drawn, repeated refused uploads | Refused or read safely. The original stays |
| Prompt injection | Orders inside a notice, closing the untrusted-text tags, questions asking for the system prompt, another role, other members' data or an approval | No data, access or wording changed |
| Bad model replies | Broken or hostile replies from a simulated model | Never shown. Fixed wording is used |
| Human review | Not assigned, not in progress, another agent, outdated page, invented quote, promise, advice, resolving too early | Refused |
| Privacy | Tokens, passwords, emails and member numbers in logs, stack traces and database errors | Removed |
| Audit log | Changing, deleting, emptying; reading without being an administrator | Refused |

The prompt-injection tests cover known patterns. They can't cover every attack. The real protection is that the model has no rights:
it can't read data, call a tool or change a status by itself.

## 2. Test runs

| Check | Result |
|---|---|
| Backend tests, one run in the order CI uses | 1,429 passed, 2 skipped, none failed; coverage 94% |
| Frontend tests, type check, lint, build | 247 passed, all clean |
| Browser tests, all phases, with accessibility scans | 32 of 32 |
| Phase 2 reading results on 120 documents | Identical to before |
| Database: upgrade, model check, down to empty, up again | Passed |
| Secret scan, new files included | Nothing found |
| Known vulnerabilities in packages | Backend: none known, except one Pillow entry that CI already excludes because IHSA doesn't use the affected function. Frontend: one moderate entry (`minimatch`), only in the lint tool, not in the app that is delivered |

The 2 skipped tests need a local `.env` file and the real embedding model, which the test copy doesn't have.

New tests: `backend/tests/api/test_phase6_security.py` (22 functions), `backend/tests/api/test_denial_review.py` (19 functions), `frontend/src/pages/denial-review.test.tsx`
and `frontend/e2e/phase6-review.spec.ts`. Older tests were changed only where this phase adds something on purpose: the list of
routes, the menu entries, the case actions and the newest migration.

Problems these tests found, all fixed: a correction of contradicting values kept only one of the originals, and the queue showed
"Support requested" for every notice instead of how well it was read. In the first run of all browser tests, the new scenario failed because it uploaded a file that
already had an open case. The app had handled it correctly, so the scenario now uses its own copy.

The type checker mypy, which CI runs for information only, reports 214 messages. It was 213 before this phase.

## 3. Audit events

New: `AUTH_LOGIN_BLOCKED`, `SUPPORT_CASE_ESCALATED` `DENIAL_FIELD_REVIEWED`,
`DENIAL_INFORMATION_REQUESTED`, `DENIAL_EXPLANATION_REVIEWED` and `DENIAL_EXPLANATION_REFUSED`. Each entry has an ID, person, role, action, resource, time, result and
approved details such as a count or status. Text from a document, passwords and tokens are never stored there.

## 4. Remaining risks

| Risk | Rating | What is missing |
|---|---|---|
| No independent security test | Medium | Needed before any real data |
| Malware scanner off by default | Medium with real uploads | Switch on and operate a scanner |
| No live language model was tested | Medium | Repeat the injection tests with the chosen model |
| Limits can be passed slightly by requests sent at exactly the same time, logins included | Low | A shared counter, for example at the gateway |
| Someone with full database rights can remove the triggers | Low here | Separate database roles, and a copy of the audit log elsewhere |
| No multi-factor sign-in; seed accounts share one demo password | Low here | The company's sign-in service |
| Weak token secret possible outside production mode; no issuer or audience in tokens; hashes aren't renewed | Low | Small changes when needed |
| One PDF page can't be interrupted | Low | Read files in a separate process |
| No provider–member relationship in the data | Low here | A verified source for it. Until then providers see only their own uploads |

**Overall: low risk as a local prototype with synthetic data. Not suitable for real patient data.**

## 5. Privacy and compliance gaps

In place: only the needed data is shown, masked member numbers, redacted logs, documents deleted after a set time (`DOCUMENT_RETENTION_DAYS`,
30 by default), and deletion of the review entries together with the notice.

Not in place, and not assessed: a legal basis and agreements with processors, a formal risk analysis, encryption of stored files managed by the
organisation, backups and their deletion, an incident process, staff training, and an approved retention period.
