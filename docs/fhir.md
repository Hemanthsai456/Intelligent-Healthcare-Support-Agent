# Data exchange in the health standard format (FHIR)

HL7 FHIR R4 (4.0.1) is the format in which health systems exchange records. Another computer system can get claims and prior authorizations from IHSA in it, and send a claim in it. All data is synthetic, and no outside system is connected.

## Not on the screens

The format is for computers, so no screen offers it. People get PDFs:

| Who | Where | What |
|---|---|---|
| Provider and claims processor | Any claim → **Download this claim (PDF)**; any prior authorization → **Download this request (PDF)** | That record with the insurer's answer |
| Provider | Claims → **Import a bill (PDF)** | The claim form is filled in from the bill. The provider checks it and submits it |
| Member | **Download my records (PDF)**, **Download this claim (PDF)** (for a denied claim: **Download the denial notice (PDF)**), **Download this request (PDF)** | The member's own records |

A claim that another system sends to the addresses below is a normal claim: same rules, same duplicate check, same history and notifications.

## Which record becomes what

| IHSA | FHIR |
|---|---|
| Member | `Patient`: only the member number. IHSA stores no name, gender or birth date for a member |
| Plan and coverage dates | `Coverage` |
| Clinic, insurer | `Organization` |
| Claim | `Claim` with `use` = `claim` |
| Prior authorization request | `Claim` with `use` = `preauthorization` |
| Where it stands, amounts, the insurer's messages | `ClaimResponse` |
| Decided claim with its amounts | `ExplanationOfBenefit` |

Every resource carries the standard mark for test data (`HTEST`). The clinic's reason for a request, and what it writes to the insurer, are left out.

## Addresses

All start with `/api/v1/fhir` and need the application's own sign-in token, except `metadata`.

| Request | Who |
|---|---|
| `GET /metadata`: what the server can do | Anyone |
| `GET /Patient/{member number}`, `GET /Coverage/{member number}` | The member, a clinic that has sent something for them, the insurer |
| `GET /Patient/{member number}/$everything` | Only the member |
| `GET /Organization/{id}` | Member, provider, claims processor |
| `GET /Claim`, `/ClaimResponse`, `/ExplanationOfBenefit`, also with `/{number}` | The member's own, the clinic's own, or all for the insurer |
| `POST /Claim/$validate`: checks a file and saves nothing | Provider |
| `POST /Claim`: sends a claim | Provider |

Search takes `_id`, `patient`, `_count` (up to 100) and, for `Claim`, `use` and `_revinclude=ClaimResponse:request`. The link `next` leads to the next page. Any other parameter is refused, because ignoring it would return more than was asked for. Errors come as `OperationOutcome`.

## What an incoming claim must look like

One member, one insurance, one service with one full date, and an amount in USD. The patient is a member number, such as `Patient/SYN-M-000001`.

- **Refused**, with the place in the file: another clinic as the provider, more than one service, another currency, different amounts in item and total, and rules or modifiers that IHSA doesn't know.
- **Named in a warning, then left out**: everything IHSA has no place for, such as a diagnosis or a service code.

## How it was checked

The tests compare every kind of resource with the published FHIR models (`fhir.resources`, version R4B, whose definitions of these resources match R4 closely). They also check who may read what, paging, that every reference in the member's file leads to something in it, and 17 kinds of wrong files. The PDFs on the screens have their own server and browser tests.

## Limits

- It wasn't tested with another organization's system or with the official HL7 validator.
- It doesn't claim to meet a national profile such as US Core, CARIN Blue Button or Da Vinci: those need names, codes and details that IHSA doesn't store.
- Signing in from another system (SMART on FHIR) isn't built.
- Prior authorization requests can be read but not sent this way, because they need a document.
