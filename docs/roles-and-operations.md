# Roles and operations

IHSA has **five roles**. Each role sees its own menu, and each menu item is one operation. This document says what every operation does, what you put in and what comes out.

All data is invented. The example outputs come from the app itself, run on 2026-12-31 and 2027-01-01 with the demo accounts.

[Overview](#1-overview) · [Member](#2-member) · [Provider](#3-provider) · [Support agent](#4-support-agent) · [Administrator](#5-administrator) · [Claims processor](#6-claims-processor) · [How the roles work together](#7-how-the-roles-work-together) · [Who can do what](#8-who-can-do-what)

## 1. Overview

| Role | Who it is | Main job in IHSA | Menu items | First page |
|---|---|---|---|---|
| **Member** | A person with health insurance | Understand their plan, claims and denials | 8 | Assistant |
| **Provider** | A doctor's office or clinic | Request prior authorizations and submit claims | 11 | Workspace |
| **Support agent** | A person on the support team | Answer cases and check what the app read | 7 | Case queue |
| **Administrator** | The person who runs the service | Watch the service, assign cases, add users | 7 | Admin dashboard |
| **Claims processor** | A person at the simulated insurance company | Decide authorization requests, claims and appeals | 4 | Claim processing |

| Operation | Member | Provider | Support agent | Administrator |
|---|:-:|:-:|:-:|:-:|
| Workspace | | ✔ | | |
| Assistant | ✔ | ✔ | ✔ | |
| My claims | ✔ | | | |
| Prior authorizations | ✔ follow | ✔ request | | |
| Plan benefits | ✔ own plan | ✔ any plan | ✔ any plan | ✔ any plan |
| Plan documents | ✔ | ✔ | ✔ | ✔ |
| Policy changes | | ✔ | ✔ | ✔ |
| Documents | ✔ | ✔ | | |
| Denial help | ✔ | ✔ | | |
| PA readiness | | ✔ | | |
| Support cases | ✔ | ✔ | | |
| Case queue | | | ✔ | |
| Denial reviews | | | ✔ | ✔ list only |
| Document review | | | ✔ | |
| Admin dashboard | | | | ✔ |
| Operations | | | | ✔ |
| Users | | | | ✔ |

The **claims processor** has four items: **Claim processing**, **Prior authorizations** (decide), **Appeals** and **Plan benefits** (any plan). The **provider** also has **Claims**.

**One rule:** the assistant explains, checks and organises. It never approves, pays or denies anything. Only a signed-in claims processor decides a claim or an authorization request.

---

## 2. Member

Demo account: `priya.member@example.test`

### 2.1 Assistant

| | |
|---|---|
| **What it does** | Answers questions about the member's plan, claims and required documents. It looks up the records or searches the plan documents, and it never guesses |
| **Input** | A typed question, a suggestion button, or speech if the speech model is installed |
| **Output** | An answer in plain words with its sources. It can be shown in English, Telugu or Hindi. If no source supports an answer, it says so and offers a person |

Example. *"What is the status of SYN-CLM-2026-000101?"* gives:

> Status: Pending information. Submitted: 2026-08-20.
> Note on your claim: Additional itemized bill requested.
> What this means: Your claim is on hold because more information is needed. It has not been rejected.

### 2.2 My claims

| | |
|---|---|
| **What it does** | Shows the member's own claims, straight from the claim records. The page updates by itself. The clinic usually sends claims ([6.2](#62-claims-provider-side)). For a bill the member paid, **Submit a claim** sends it |
| **Input** | Nothing for the list. A status filter or a claim number to find one claim. For a new claim: date, doctor or clinic, service, amount and, if possible, the bill |
| **Output** | A list with claim number, status and dates. Opening a claim shows its provider, plan, service date, what the status means, every step so far, and the payment split once it is paid |

| Status | Meaning |
|---|---|
| Received | Waiting to be processed |
| Under processing | Being processed |
| Pending information | Something is missing |
| Processed – paid | Finished, payment was issued |
| Processed – denied | Finished, the claim was not paid |
| Cancelled | Stopped by whoever sent it, before a decision |

**A claim the member sent** can also be answered, corrected or cancelled by the member, until it is decided. **Download my records (PDF)** saves the plan, all claims with their amounts and history, appeals and prior authorizations as a document to read or print. **Download this claim (PDF)**, inside a claim, saves only that one. For a denied claim the button is **Download the denial notice (PDF)**: it states the date, the reason and its code, and **Denial help** can read it; a prior authorization has **Download this request (PDF)**. The clinic doesn't see a claim the member sent. An approved prior authorization for that service and date is added by itself. A claim the clinic sent can only be read.

### 2.3 Plan benefits

| | |
|---|---|
| **What it does** | Shows what the member's own plan says about each service |
| **Input** | Nothing. A category can be chosen |
| **Output** | A table: cost in the network, cost outside it, visit limit, and whether prior authorization is needed |

Example from the Gold Plan:

| Service | In network | Out of network | Prior authorization |
|---|---|---|---|
| MRI (outpatient) | 20% coinsurance | 40% coinsurance | Listed as required |
| X-ray | $0 copay | 30% coinsurance | Not listed |

### 2.4 Plan documents

| | |
|---|---|
| **What it does** | Lets the member search and read the documents the assistant answers from |
| **Input** | Search words, for example "prior authorization MRI" |
| **Output** | Matching passages with document name, version and date. The whole document can be opened. Older versions are marked |

### 2.5 Documents

| | |
|---|---|
| **What it does** | Stores a file privately and reads it. This is the normal scan |
| **Input** | A PDF, PNG or JPEG, up to 10 MB and 20 pages. Then **Analyze document** |
| **Output** | On the same page: the document type, the full text that was read, a table of details with page number and confidence, and any warnings |

Example, a lab report: type *Lab report*, member number *SYN-M-000001*, collection date *December 14, 2026*, report date *December 16, 2026*.

The scan only reads. It changes no claim and sends nothing to an insurer.

### 2.6 Denial help

| | |
|---|---|
| **What it does** | Explains a denial letter and compares it with the plan's rules |
| **Input** | The denial letter, then a check of the details that were read |
| **Output** | An explanation with a source for each statement, answers to questions about the letter, and a button to ask a person |

The explanation has six parts:

| Part | Example for a denied lumbar spine MRI |
|---|---|
| What happened | A request for prior authorization was denied |
| Why | The physical therapy notes were not included. The coverage criteria were not met |
| What it means | The plan recorded a denial. A review can be requested |
| What is missing | Physical therapy notes, referral letter |
| What to do next | Ask the provider's office which documents were sent |
| Important | Appeal deadline stated in the notice: June 19, 2027 |

The app never works out a deadline. It shows only the one printed in the letter.

### 2.7 Support cases

| | |
|---|---|
| **What it does** | Sends a request to a person and lets the member follow it |
| **Input** | A category and a short description, or **Request Human Support** on a denial |
| **Output** | A case number such as *CASE-2026-000001*, the current status, the history and the agent's answer |

The member can add notes, cancel a case nobody has taken yet, and reopen a resolved case within 14 days.

---

## 3. Provider

Demo account: `casey.provider@example.test`

Providers see only what their clinic sent: its own claims and authorization requests ([6.2](#62-claims-provider-side), [6.3](#63-prior-authorizations)), and the files they uploaded. They **can't open a member's claims list**. In the assistant, *"Show my claims"* gives: "Your account can't look up member claims."

### 3.1 Workspace

| | |
|---|---|
| **What it does** | Start page with links to the provider's tasks |
| **Input** | A click |
| **Output** | Opens denial help, plan benefits, the assistant, documents or the readiness check |

### 3.2 Assistant

Works as in [2.1](#21-assistant), with answers about requirements instead of claims.

Example. *"What is needed for a lumbar MRI?"* gives:

> A prior authorization request for a lumbar spine MRI must include: the requested service date, the ordering provider's 10-digit identifier, documentation of the duration of conservative therapy. [source: Imaging Prior Authorization Guide]

### 3.3 Plan benefits

Same output as [2.3](#23-plan-benefits), but for **any** plan. The input is a plan code, for example `SYN-PLAN-GOLD-01`.

### 3.4 Plan documents

Same as [2.4](#24-plan-documents).

### 3.5 Policy changes

| | |
|---|---|
| **What it does** | Compares two versions of one plan document |
| **Input** | A document and two versions |
| **Output** | The text that was added, removed or changed, and which document requirements should be checked again |

Example: the *Imaging Prior Authorization Guide*, version 1.0 compared with 2.0.

### 3.6 Documents

Same as [2.5](#25-documents). Providers mostly upload request forms, referral letters and clinical notes. The results are used in the readiness check.

### 3.7 Denial help

Same as [2.6](#26-denial-help), for a denial the provider received.

### 3.8 PA readiness

PA means prior authorization: permission from the plan before a service.

| | |
|---|---|
| **What it does** | Checks whether the papers for a request are complete, before it is sent |
| **Input** | A service, and one or more analyzed documents |
| **Output** | A checklist. Each requirement has a result, the place where it was found and the next step |

Example with an incomplete MRI request form. Result: **2 satisfied, 3 missing, 1 for a person**.

| Requirement | Result | Next step |
|---|---|---|
| Requested service date | Satisfied | |
| Ordering provider identifier | Missing | Add it to the form and upload it again |
| Duration of conservative therapy | Missing | Add it to the form and upload it again |
| Member number | Satisfied | |
| Referral letter | Missing | Upload a referral letter |
| Supporting rationale | Needs manual review | A support reviewer checks it |

A fourth result, *Unreadable*, means the text is there but couldn't be read well. The checklist can be sent to a support agent. **"Complete" is not an approval.**

### 3.9 Support cases

Same as [2.7](#27-support-cases).

---

## 4. Support agent

Demo account: `sam.agent@example.test`

An agent sees a customer's notice or documents **only after taking the case**. Before that, only a short summary is shown.

### 4.1 Case queue

| | |
|---|---|
| **What it does** | Shows all waiting cases and the agent's own cases |
| **Input** | Filters for status, category or case number, then an action on a case |
| **Output** | The case with its history and shared documents. Most actions change the status, which the customer can follow. Staff-only notes stay hidden from the customer |

| Action | What happens |
|---|---|
| Assign to me | The agent takes the case |
| Start work | The case is in progress |
| Release | The case goes back to the queue |
| Ask requester for information | The case waits for the customer's reply |
| Add note | A note for the customer, or for staff only |
| Resolve | Ends the case with an answer the customer can read |
| Escalate | Gives the case up, so an administrator can assign it to someone else |
| Reopen, Close | Continues a resolved case, or ends it for good |

Two aids help the agent: a **handoff summary** of the case, and a list of **possibly related cases**.

### 4.2 Denial reviews

| | |
|---|---|
| **What it does** | A person checks a denial result when a customer asks for help |
| **Input** | The agent confirms or corrects each detail, or marks it as not in the notice. Then the agent writes an explanation |
| **Output** | The customer sees the corrected details and the explanation, marked as written by a person |

A case can't be resolved too early. Trying it without an explanation gives: "The notice hasn't been fully reviewed yet, so the case can't be resolved."

The agent can correct what the app read. The agent can't change the insurer's decision.

### 4.3 Document review

| | |
|---|---|
| **What it does** | Lists values the app wasn't sure about, and readiness points a person must check |
| **Input** | A decision on each value, with a correction if needed |
| **Output** | The checked value is saved beside the original value, with the reviewer's decision |

### 4.4 Assistant

Works as in [2.1](#21-assistant), and can also use the internal procedures for staff.

Example. *"When do I escalate a case?"* gives:

> When a member reports a possible privacy incident, when a case has been open for more than 10 business days, or when two agents disagree on a resolution. [source: Support Agent Procedures (Internal)]

### 4.5 Plan benefits, Plan documents, Policy changes

Same as [3.3](#33-plan-benefits), [2.4](#24-plan-documents) and [3.5](#35-policy-changes). Agents use them to look up an answer.

---

## 5. Administrator

Demo account: `alex.admin@example.test`

Administrators see numbers and lists. They **can't read uploaded documents, denial notices or conversations**.

### 5.1 Admin dashboard

| Tab | What it does | Output |
|---|---|---|
| Overview | Counts the activity in a chosen period | Open cases, cases created and resolved, questions asked, failed analyses, refused access |
| Support operations | Shows how the support team is doing | Age of open cases, work per agent, time to resolve, repeated work |
| Knowledge gaps | Finds questions the assistant couldn't answer | Topics, how often they were asked, and services without a requirement list |
| Audit log | Shows who did what and when | Time, person, action, result. The page is read-only, and later changes to the log can be detected |
| Cases | Lists all cases | The administrator can assign, unassign, close or cancel them |

The input is a date range. For the audit log it is a filter.

### 5.2 Operations

| | |
|---|---|
| **What it does** | Shows whether the service is healthy |
| **Input** | Nothing. **Refresh** loads it again |
| **Output** | Alerts, waiting and failed jobs, response times, results of the upload check, and whether the audit log is intact |

### 5.3 Users

| | |
|---|---|
| **What it does** | Shows all accounts, adds new ones, and helps or blocks existing ones |
| **Input** | Role, name, email name, password, and a plan (member) or organization (provider, agent) |
| **Output** | The new account appears in the list. The user signs in with the password they were given and must replace it at once |

**Manage**, next to a user:

| Action | What happens |
|---|---|
| **Block** | The user is signed out at once and can't sign in. Nothing is deleted. For a support agent, the page says how many cases have to go to someone else |
| **Unblock** | They can sign in again, with a new session |
| **Reset password** | A temporary password is shown once. It works for 24 hours, and the user must replace it. Give it to them only after checking who they are |
| **Turn off two-step sign-in** | For someone who lost both their phone and their recovery codes |

When someone uses **Forgot your password?** on the sign-in page, the administrator hears about it from the bell. Administrator accounts can't be created, blocked or reset here.

### 5.3.1 My account, for every role

Choosing your own name at the top opens **My account**:

- **Password**: needs the current one. Every other session ends.
- **Two-step sign-in**: scan the picture with an authenticator app, type one code, and save the 8 recovery codes. From then on, signing in needs the password and a code.

### 5.4 Denial reviews

Shows the list of review requests with masked member numbers, for example `•••••••••001`. The administrator can see how the work is going, but not open a notice.

### 5.5 Plan benefits, Plan documents, Policy changes

Same as [3.3](#33-plan-benefits), [2.4](#24-plan-documents) and [3.5](#35-policy-changes).

---

## 6. Claims processor

Demo accounts: `morgan.processor@example.test` and `riley.processor@example.test`. There are two because an appeal can't be decided by the person who denied the claim. This is the simulated insurer. No real payment is made. The role has no assistant, and can open only the documents attached to a claim, a request or an appeal.

### 6.1 Claim processing

| | |
|---|---|
| **What it does** | Shows the claims that providers and members sent, oldest first, with facts from the records: was coverage active, is the service in the plan, does the prior authorization number match a real approval for this member, clinic, service and date, was the same visit also claimed by someone else. The facts decide nothing; the person does |
| **Input** | **Start processing**, then **Pay** (allowed amount and the member's share), **Ask for information** (reason and message) or **Deny** (reason and message) |
| **Output** | A new status, a step in the claim's history that can't be changed, and an audit entry. The provider and the member see it within about 10 seconds, without reloading |

### 6.2 Claims (provider side)

Provider menu item **Claims**. The provider checks a member's coverage on a date, submits the claim, follows it and answers when the insurer asks. A provider sees only the claims of its own organization. The same member, service and date can't be submitted twice unless the first claim was denied or cancelled. Files can be attached when submitting or replying, and an approval on file fills in its number by itself.

Until the decision, the claim can be changed:

- **Correct this claim**: date, service, amount or authorization number, with a reason. The history keeps the old and the new value. If the insurer still has the old version open, its decision is refused and the page has to be reloaded.
- **Cancel this claim**: final, after a question. A new claim for the visit can then be sent.

**Import a bill (PDF)** fills in the claim form from a bill, as a PDF or a photo: member number, service date, service, total amount and authorization number. Anything the bill doesn't say clearly stays empty and is named. Nothing is sent until the provider has checked the form and chosen **Submit claim**.

**Download this claim (PDF)** saves the claim as a document to read or print. The claims processor has the same button. Another computer system can use the [health standard format](fhir.md) instead.

A paid claim can't be corrected or taken back in this prototype. After a denial, send a new claim or appeal.

### 6.3 Prior authorizations

| | |
|---|---|
| **Provider** | **New request**: member number, planned date, service, why it is needed, and at least one document. Answers the insurer's questions with text and files, and can cancel before a decision |
| **Claims processor** | Sees urgent requests first. Opens the attached documents, then **Start review**, and **Approve** (first and last valid day), **Ask for information** or **Deny** (reason and message) |
| **Member** | Sees each request, its status, valid dates and the insurer's messages. The provider's notes and files are not shown |

An approval is not a promise of payment: the claim is still checked. The insurer can open only attached files, through a link that works for a few minutes, and every download is logged. A file attached to an open claim or request can't be deleted; it is kept for 30 days after the decision.

### 6.4 Appeals

| | |
|---|---|
| **Who can file** | The member, in **My claims**, or the clinic, in **Claims**: open the denied claim and choose **Appeal this denial** |
| **Input** | Why the decision should change, and files if there are any. The person who filed can answer questions, and can withdraw before a decision |
| **Who decides** | A claims processor who did **not** deny the claim. The other one can read the appeal, but has no decision buttons and the server refuses the attempt |
| **Output** | **Overturn and pay**: the claim becomes paid, with the amounts. **Keep the denial**: the claim stays denied, with the reason. This is final in the prototype |

The member and the clinic both see that an appeal exists, its status and the insurer's messages. They don't see each other's reason, replies or files. There is one appeal per claim, unless the first one was withdrawn. IHSA shows no appeal deadline, because the claim record doesn't hold one: the denial letter does.

### 6.5 Notifications

The **bell** at the top of every page counts the changes you haven't read. Choosing one opens the record it is about. It checks for news every 10 seconds.

| Role | Hears about |
|---|---|
| **Member** | Their claims, authorization requests and appeals: sent, questioned, decided. Their support cases: taken, answered, resolved |
| **Provider** | The clinic's claims and requests: started, questioned, decided. Appeals on the clinic's claims |
| **Claims processor** | New, corrected and cancelled claims, new requests and appeals, and answers to questions. The processor who denied a claim isn't told about its appeal, because they can't decide it |
| **Support agent** | New cases, cases given to them, and the customer's replies |
| **Administrator** | Escalated cases that need another agent, and people who forgot their password |

Nobody is told about their own action. A notification holds the number and what happened, never a message, a reason or an amount. The cleanup script deletes notifications after 90 days. IHSA doesn't send email or text messages.

---

## 7. How the roles work together

**A prior authorization, then the claim**

```mermaid
flowchart LR
    A["Provider sends the request with documents"] --> B["Submitted"]
    B --> C["In review"]
    C -- "Insurer asks" --> D["Pending information"]
    D -- "Provider replies" --> C
    C -- "Insurer approves" --> E["Approved for a period"]
    C -- "Insurer denies" --> F["Denied with a reason"]
    E --> G["Provider's claim carries the number, and the insurer sees that it is valid"]
```

**A claim, from the visit to the decision**

```mermaid
flowchart LR
    A["Provider checks coverage and submits"] --> B["Received"]
    B --> C["Under processing"]
    C -- "Insurer asks" --> D["Pending information"]
    D -- "Provider replies" --> C
    C -- "Insurer pays" --> E["Paid: the member sees the amounts"]
    C -- "Insurer denies" --> F["Denied: the member sees the reason"]
    D -- "No reply" --> F
    F --> G["Member opens Denial help or Support cases"]
    F --> H["Member or clinic appeals"]
    H -- "Another processor overturns" --> E
    H -- "Denial is kept" --> I["Stays denied, with the reason"]
```

**A denied request**

Example: Priya's MRI request was denied.

```mermaid
flowchart TD
    A["Member uploads the denial letter"] --> B["IHSA reads and explains it"]
    B --> C{"Is a person needed?"}
    C -- "No" --> D["Member reads the explanation"]
    C -- "Yes" --> E["Member asks for support: a case is created"]
    E --> F["Support agent takes the case"]
    F --> G["Agent checks the details and writes an explanation"]
    G --> H["Member sees the reviewed answer"]
    F -- "Agent escalates" --> I["Administrator assigns another agent"]
    I --> F
```

The provider's part is separate: use **PA readiness** to find missing papers *before* sending a request, so this kind of denial is less likely.

## 8. Who can do what

The server checks the role on **every** request. Hiding a menu item is only for convenience. These were tried on 2026-12-31, and the claim rows on 2027-01-01:

| Attempt | Answer |
|---|---|
| Member opens another plan's benefits | Not found |
| Member opens the user list | Refused |
| Provider or agent opens a member's claims list | Refused |
| Provider opens another clinic's claim | Not found |
| Anyone except a claims processor decides a claim | Refused |
| Anyone except a claims processor decides an authorization request | Refused |
| Claims processor downloads a file attached to a claim or request | Allowed, and logged |
| Claims processor downloads any other file | Not found |
| Provider attaches someone else's document | Refused |
| The processor who denied a claim decides its appeal | Refused |
| Member appeals someone else's claim | Not found |
| Member corrects or cancels a claim the clinic sent | Not found |
| Clinic opens a claim a member sent | Not found |
| Anyone corrects or cancels a decided claim | Refused |
| Clinic opens a file the member sent with an appeal | Not found |
| Blocked user goes on in an open session, or signs in again | Refused |
| User with a temporary password opens anything before replacing it | Refused |
| Administrator blocks or resets another administrator | Refused |
| Claims processor opens the assistant or support cases | Refused |
| Provider opens the case queue | Refused |
| Agent opens a denial notice before taking the case | Not found |
| Agent opens the same notice after taking the case | Allowed |
| Administrator opens a denial notice | Refused |
| Administrator opens uploaded documents | Refused |

More detail: [user guide](user-guide.md) with pictures, [security and privacy](security-and-privacy.md), [release report](release-report.md) with known limits.
