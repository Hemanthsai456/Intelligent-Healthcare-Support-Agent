# Denial Explanation Assistant, Phase 6: security audit

Done on 2026-12-30 on commit `f452cfa`, before anything was changed, by reading the code and running it. A statement in the README did
not count as proof. This was an internal review by the project itself. No outside security tester was involved.

Risk levels describe this prototype if it were opened to real users: **High** = other people's data or accounts could be reached, or
a protection could be removed; **Medium** = a protection has a gap that needs a special situation; **Low** = hardening.

## 1. Problems found

No High problem was found. 16 were found in total: 6 Medium and 10 Low.

| # | Problem | Where | Risk | What could happen | Measure | Status |
|---|---|---|---|---|---|---|
| 1 | A support agent kept access to the customer's documents, conversation and checklists after the case was closed or cancelled | Case-linked access checks | Medium | Staff could read documents for work that is finished | Access ends when the case is closed or cancelled | Fixed |
| 2 | Text in a PDF could contain the same tags that mark document text as untrusted for the language model | `documents/llm_extraction.py` | Medium | Text in a document could look as if it stood outside the untrusted part | These tags are made harmless in the page text | Fixed |
| 3 | Error text from the database and from input checks could repeat the values it was given | Logging, `db/session.py` | Medium | Personal details in log files | Values are hidden at the source, and logs are redacted a second time | Fixed |
| 4 | Several costly requests had no limit: refused uploads, page text (OCR), comparisons, evidence, support cases | Services | Medium | One account could keep the server busy or fill the case queue | Hourly limits per account | Fixed |
| 5 | Login guesses sent at the same moment all passed the limit check | `auth_service.py` | Medium | More guesses than allowed | Checked again after the password check; a block is written to the audit log | Reduced, see section 4 |
| 6 | The audit log refused changes and deletions, but the whole table could be emptied (`TRUNCATE`) | Database | Medium | Someone with database access could remove the trail | A trigger refuses it | Fixed |
| 7 | One page that couldn't be drawn made the whole document fail | `documents/extraction.py` | Low | A good notice is reported as unreadable | That page is marked unreadable, the rest is kept | Fixed |
| 8 | Checking an uploaded PDF had no time limit | `documents/validation.py` | Low | A built-to-be-slow file holds a worker | A deadline between pages (20 seconds) | Fixed |
| 9 | API answers had no `X-Frame-Options` or `Referrer-Policy` | `core/middleware.py` | Low | Weaker protection in old browsers | Both added | Fixed |
| 10 | A blocked login left no audit entry | `auth_service.py` | Low | An attack is harder to notice | `AUTH_LOGIN_BLOCKED`, once per block | Fixed |
| 11 | The length of the token secret is enforced only in production mode | `core/config.py` | Low | A weak secret on a shared test system | Documented. The local secret was checked and is long enough | Open |
| 12 | Tokens carry no issuer or audience | `core/security.py` | Low | Matters once a second service shares the secret | Documented | Open |
| 13 | Password hashes aren't renewed when the Argon2 settings change | `core/security.py` | Low | Old hashes stay weaker | Documented | Open |
| 14 | The malware scanner exists but is off by default | Uploads | Low here | An infected PDF is stored and can be downloaded by the agent | Has to be switched on before real use | Open |
| 15 | A single PDF page can't be interrupted while it is read | PDF library | Low | One page can take long | Upload limits and the time limit for the whole job | Open |
| 16 | The data has no link between providers and members | Data model | Low here | Nobody can check whether a provider treats a member | Providers have **no** access to member records, only to their own uploads | Open, on purpose |

Missing before this phase, rather than unsafe: a queue for denial reviews, a way for agents to correct and explain, conditions for
"resolved", escalation, and staff-only notes. See the [review workflow](phase-6-human-review.md).

## 2. Protections that were already there and work

| Area | Verified in the code and with tests |
|---|---|
| Passwords | Argon2id. An unknown email takes the same time and gives the same message as a wrong password |
| Sessions | Signed tokens (HS256) for 30 minutes. Logging out revokes them. There are no refresh tokens |
| Roles | Read from the database on every request. A role written into a token changes nothing |
| Limits | Failed logins per email and per address, uploads, analyses and explanations |
| Ownership | Checked on the server for each notice. Someone else's gives "Not found" |
| Files | Type, content, size, pages and image size are checked. Stored under random names in a private folder or bucket |
| Downloads | Signed links, 15 minutes at most, and access is checked again when they are used |
| Language model | It has no rights of its own. Tools and data are chosen by code. Its text is shown only after checks, otherwise fixed wording is used |
| Errors | One format with an error ID, no stack trace or path |
| Audit log | Append-only, each entry chained to the one before, and only approved details are stored |
| Browser | Text is never interpreted as HTML. No key or password is in the frontend. Content security policy in nginx |

The existing sign-in system is adequate, so it was kept.
