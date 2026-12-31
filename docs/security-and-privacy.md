# Security and privacy

How IHSA protects data, what was tested, and what is still open. The state is 2026-12-30.

**No compliance is claimed.** IHSA wasn't assessed for HIPAA, SOC 2 or any other standard, and no independent security test took place. It is a prototype for synthetic data
and **must not be used with real patient data**.

Sources: [security audit](denial-assistant/phase-6-security-audit.md), [security evaluation](denial-assistant/phase-6-security-evaluation.md), [test report](denial-assistant/phase-7-report.md).

## 1. Sign-in

| Topic | What is built |
|---|---|
| Passwords | Argon2id hashes. An unknown email gets the same answer as a wrong password, and takes about as long |
| Guessing | After 5 failures in 15 minutes the account is blocked for a while, and there is a limit per network address. A block is written to the audit log |
| Tokens | Signed (HS256), 30 minutes by default. They hold no permission that counts: role and status are read from the database on every request |
| Signing out | The token goes on a list of ended tokens |
| In the browser | `sessionStorage`, gone when the tab closes |
| Own password | At least 12 characters, new, and without the person's name. A change ends every other session |
| First and temporary passwords | Chosen by an administrator, so nothing else works until the user replaces them. A reset password is shown once and expires after 24 hours |
| Two-step sign-in | Optional, off by default. Codes from any authenticator app (RFC 6238), each used once, and 8 recovery codes that are stored as keyed hashes. Wrong codes count as wrong passwords. The secret isn't stored: it is worked out from `JWT_SECRET` and a random value, so changing `JWT_SECRET` means setting it up again |
| Blocking | Ends every session at once. A blocked user gets the same answer as for a wrong password |
| Administrator accounts | Can't be blocked or reset in the app, so one stolen account can't lock out or take over another |
| Forgotten password | The request goes to the administrators. The answer never says whether the account exists. They have to check who is asking: IHSA can't |
| Not built | Self-registration, refresh tokens, password reset by email, making two-step sign-in compulsory, single sign-on |

## 2. Who can see what

| Role | Can | Can't |
|---|---|---|
| Member | Own claims, changing only those they sent, benefits of the own plan, own documents, notices, conversations and cases | Anything of another member or another plan |
| Provider | Plan benefits, requirements, own uploads, readiness checklists, own cases | Member records, claims of other clinics or sent by a member, and documents of others. No provider–member relationship is stored, so none is assumed |
| Support agent | Case queue. Documents, notices and claims of cases assigned to them, while the case is open | Anything else, and changing an insurer's decision |
| Administrator | List, create, block and reset users, metrics, audit log, case list and assignment, plan documents | Text of notices and documents, conversations |

The exact permissions are in the [API reference](api-reference.md#permissions-per-role).

- **Three checks for each request:** a valid token, a role with the permission, and ownership of the record. Someone else's record is answered with "not found".
- **The menu is no protection.** It only hides what can't be used. The backend refuses in any case.
- **Search** filters by role and plan in the database query, before anything is ranked.

## 3. Files

1. Type, real content, size (10 MB), pages (20) and image size are checked. Encrypted and damaged PDFs are refused.
2. The file gets a random name in a private folder or bucket. It is never served as a web address.
3. A download needs a signed link that lasts 5 minutes by default and 15 at most. Access is checked again when it is used, and each use is recorded.
4. A malware scanner can be connected and puts suspicious files into quarantine. **It is off by default**, and such files are marked "not scanned".
5. Documents expire after 30 days by default. The cleanup script has to be scheduled.

## 4. Sensitive data

- The page asks people not to upload real information, and all supplied data is synthetic.
- The full text of an upload isn't stored. Quotes and details from it are.
- Logs contain no tokens, passwords, document text or database values. Emails and member numbers are removed.
- In the chat, a helper masks social security and card numbers. In feedback comments it also masks other personal details. It works by patterns and can miss things.
- In the review queue, the member number is masked and the text of the notice is held back until an agent takes the case.
- Embeddings, OCR and speech run on the server itself. Audio is never stored.
- **With Claude switched on, questions, passages and page texts of uploads go to an outside company.** This is off by default. Translation of free text needs a second switch that states the approval.

## 5. Language model and prompt injection

| Protection | Effect |
|---|---|
| Rules, not the model, choose tools, searches and data | An instruction in a document has nothing it could trigger |
| Tools: a fixed list of six, checked input, permission, call limit | An unknown tool or extra field is refused |
| One tool prepares a support case, but only the user's confirmation creates it | No silent action |
| Text from documents is marked as untrusted, and imitated marks are made harmless | Instructions stay data |
| Replies of a model are checked: citations, quotes, numbers, promises | Broken replies are thrown away |
| Rewording of explanations is off | The checks missed 8 of 15 planted mistakes in the last test |

The language model is never a security boundary. Attacks were tested with known patterns and simulated replies. **No attack was tried through a live model.**

## 6. People decide

IHSA can't approve, deny, reverse or appeal anything: there is no such function. Unclear, contradicting or missing evidence leads to a person. An agent's correction needs the page and the printed words,
stays beside the original, and can't be changed afterwards. [How the review works](denial-assistant/phase-6-human-review.md).

## 7. Audit log

Sign-ins, refusals, reading of claims and documents, explanations, reviews, cases, downloads and administration are recorded with person, role, action, result and time. The database refuses to change, delete or empty it.
Each entry holds the hash of the one before, so a later change is noticeable: `python -m scripts.verify_audit_chain`. Someone with full rights over the database could still remove these protections.

## 8. What was tested

| Area | Tried | Result |
|---|---|---|
| Sign-in | Forged, expired and altered tokens, a role written into a token, repeated wrong passwords, use after signing out | Refused |
| Access | Every address of a notice as another member, provider, agent without the case and administrator | Nothing visible |
| After a case ends | Agent's access | Ends |
| Files | Wrong type, damaged, too large, too many pages, paths in names | Refused, or read safely |
| Injection | Orders in notices and questions, imitated marks, requests for the system prompt or other people's data | No data, access or wording changed |
| Audit log | Changing, deleting, emptying, reading without permission | Refused |
| Secrets | Scan of all project files and of the history in CI | None found |
| Packages | pip-audit, npm audit | One known Pillow entry without a fix, in a function IHSA doesn't use. One moderate entry in a lint tool that isn't delivered |

These are the project's own tests: they are in `backend/tests/api/test_phase6_security.py`, `test_security_baseline.py`, `test_denial_journey.py` and the browser tests.

## 9. Findings and fixes

The audit in Phase 6 found 16 problems: none high, 6 medium, 10 low. Ten were fixed or reduced, among them agents keeping access after a case had ended, missing limits on costly requests, values in error texts,
and an audit log that could be emptied. Phase 7 found two high problems in the check of reworded sentences. They only matter with a model connected. One was fixed; because of the other, rewording was switched off.

## 10. Remaining risks

| Risk | Rating | What is missing |
|---|---|---|
| No independent security test | Medium | Needed before any real data |
| Malware scanner off by default, never run with ClamAV | Medium with real uploads | Switch on and operate |
| No live language model tested | Medium | Repeat the tests with the chosen model |
| The checks on reworded sentences are weak | Medium if switched on | Better checks, or leave it off |
| Limits can be passed slightly by simultaneous requests | Low | A shared counter, for example at a gateway |
| A database superuser can remove the protections of the audit log | Low here | Separate roles, a copy elsewhere |
| Two-step sign-in is optional, one shared demo password | Low here | The organisation's sign-in |
| Weak token secret possible outside production mode, no issuer or audience in tokens, old hashes aren't renewed | Low | Small changes |
| A single PDF page can't be interrupted while it is read | Low | Read files in a separate process |

**Missing for real use, and not assessed:** legal basis and contracts, a formal risk analysis, managed encryption of stored files, backups and their deletion, an incident process, training, and an approved retention time.
