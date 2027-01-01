# IHSA: roles and operations

IHSA has **five roles**. Each role signs in to its own menu, with 37 menu entries in all. This guide says for each one what it does, what you do, and what comes out.

| Role | Who it is | Operations |
|---|---|---|
| **Member** | A person with health insurance | 8: Assistant, My claims, Prior authorizations, Plan benefits, Plan documents, Documents, Denial help, Support cases |
| **Provider** | A doctor's office or clinic | 11: Workspace, Assistant, Prior authorizations, Claims, Plan benefits, Plan documents, Policy changes, Documents, Denial help, PA readiness, Support cases |
| **Claims processor** | A person at the insurance company (simulated) | 4: Claim processing, Prior authorizations, Appeals, Plan benefits |
| **Support agent** | A person on the support team | 7: Assistant, Plan benefits, Plan documents, Policy changes, Case queue, Denial reviews, Document review |
| **Administrator** | The person who runs the service | 7: Plan benefits, Plan documents, Policy changes, Denial reviews, Admin dashboard, Operations, Users |

**One rule:** The assistant explains and checks. It never approves, pays or denies. Only a signed-in claims processor decides.

## 1. Member

Understands their plan, sends in bills, follows claims, and gets help with a denial. A member sees only their own records.

Demo account: Priya (priya.member@example.test)

| Operation | What it does | What you do | Output |
|---|---|---|---|
| **Assistant** | Answers questions about the member's plan, claims and documents. It looks up the records or searches the plan documents, and doesn't guess. | Type or speak a question, or click a suggestion. | An answer in plain words with its sources, in English, Telugu or Hindi. If nothing supports an answer, it says so and offers a person. |
| **My claims** | Shows all of the member's claims and lets them send in a bill they paid themselves. A denied claim can be appealed here. | Open a claim, or choose **Submit a claim** and give the date, doctor, service and amount. **Appeal this denial** needs a reason. | The claim's status, every step so far and, once paid, how much the plan pays and how much the member pays. A new claim gets a number. All records can be downloaded as a PDF to read or print. |
| **Prior authorizations** | Shows the permissions the clinic asked the insurer for before a service. The member only follows them. | Nothing. The page updates by itself. | Each request with its status, the insurer's messages and, if approved, the dates between which it is valid. |
| **Plan benefits** | Shows what the member's own plan says about each service. | Nothing, or choose a category. | A table with the cost inside the network, the cost outside it, visit limits, and whether prior authorization is needed. Example: MRI, 20% in network, 40% outside, authorization required. |
| **Plan documents** | Searches the plan's guides and rules, the same ones the assistant answers from. | Type search words, such as "prior authorization MRI". | Matching passages with the document's name, version and date. The whole document can be opened. |
| **Documents** | Stores a file privately and reads the text in it. | Upload a PDF, PNG or JPEG, then choose **Analyze document**. | The type of document, the text that was read, and a table of details with page number and confidence. It changes no claim and sends nothing to the insurer. |
| **Denial help** | Explains a denial letter in simple words and compares it with the plan's rules. | Upload the letter and check the details that were read. | What happened, why, what it means, what is missing, what to do next, and the appeal deadline if the letter states one. The member can ask questions or ask for a person. |
| **Support cases** | Sends a request to the support team and follows it. | Choose a category and describe the problem. | A case number, such as CASE-2026-000001, the current status, the history and the agent's answer. |

## 2. Provider

Asks for permission before a service, sends claims after it, and answers the insurer. A clinic sees only what it sent itself.

Demo account: Jordan (jordan.provider@example.test)

| Operation | What it does | What you do | Output |
|---|---|---|---|
| **Workspace** | The provider's first page, with links to the daily tasks. | Click a task. | The chosen page opens. |
| **Assistant** | Answers questions about document requirements, plan rules and benefits. It can't look up a member's claims. | Type or speak a question, such as "What is needed for a lumbar MRI?" | The list of required papers, or another answer, with its sources. |
| **Prior authorizations** | Asks the insurer for permission before a service. | Choose **New request**: member number, planned date, service, reason and at least one document. Reply if the insurer asks something. | A request number and its status: submitted, in review, more information needed, approved for a period, or denied with a reason. It can be cancelled before the decision. |
| **Claims** | Sends the insurer a claim after a visit and follows it to the decision. | Choose **New claim**, check the member's coverage, then give the service and amount. Or choose **Import a bill (PDF)**: the form is filled in from the bill, and you check it. | A claim number, its status and history, and the payment amounts or the reason for a denial. Until the decision it can be corrected or cancelled. A denial can be appealed. |
| **Plan benefits** | Shows the benefits of any plan. | Type a plan code, such as SYN-PLAN-GOLD-01. | A table with costs, visit limits, and whether prior authorization is needed. |
| **Plan documents** | Searches the plan's guides and rules. | Type search words. | Matching passages with the document's name, version and date. |
| **Policy changes** | Compares two versions of the same plan document. | Choose a document and two versions. | The text that was added, removed or changed, and which document requirements to check again. |
| **Documents** | Stores and reads the clinic's papers, such as request forms, referral letters and clinical notes. | Upload a file, then choose **Analyze document**. | The type of document, the text, and a table of details with page number and confidence. The readiness check uses these results. |
| **Denial help** | Explains a denial letter that the clinic received. | Upload the letter and check the details that were read. | What happened, why, what is missing and what to do next, each with its source. |
| **PA readiness** | Checks whether the papers for a prior authorization are complete before the request is sent. | Choose a service and one or more analyzed documents. | A checklist. Each requirement is satisfied, missing, unreadable, or for a person to check, with the next step. "Complete" is not an approval. |
| **Support cases** | Sends a request to the support team and follows it. | Choose a category and describe the problem. | A case number, the current status, the history and the agent's answer. |

## 3. Claims processor

Makes the insurer's decisions. This is the only role that can approve, pay or deny. There are two accounts because the person who denied a claim can't decide its appeal.

Demo account: Morgan (morgan.processor@example.test) and Riley (riley.processor@example.test)

| Operation | What it does | What you do | Output |
|---|---|---|---|
| **Claim processing** | Shows incoming claims, oldest first, with checks from the records: coverage on the date, service in the plan, valid authorization, no other claim for the same visit. | Choose **Start processing**, then **Pay** with the amounts, **Ask for information**, or **Deny** with a reason. | The claim gets its new status. The member and the clinic see it within about 10 seconds and get a notification. No real money is paid. |
| **Prior authorizations** | Shows requests from clinics, urgent ones first, with the attached documents. | Open the documents and choose **Start review**. Then **Approve** with first and last valid day, **Ask for information**, or **Deny** with a reason. | The request is approved for a period, waits for the clinic, or is denied. The clinic and the member see the result. |
| **Appeals** | Shows appeals against denied claims. | Read the reason and the files. Then ask a question, choose **Overturn and pay**, or **Keep the denial**. | The claim is paid with its amounts, or stays denied with a reason. This decision is final in the app. |
| **Plan benefits** | Shows the benefits of any plan, to check a claim against. | Type a plan code. | A table with costs, visit limits, and whether prior authorization is needed. |

## 4. Support agent

Answers people who asked for help. An agent sees a customer's documents only after taking the case.

Demo account: Sam (sam.agent@example.test)

| Operation | What it does | What you do | Output |
|---|---|---|---|
| **Assistant** | Answers the agent's questions, also from the internal staff procedures. | Type a question, such as "When do I escalate a case?" | An answer with its sources. |
| **Plan benefits** | Shows the benefits of any plan, to answer a customer. | Type a plan code. | A table with costs, visit limits, and whether prior authorization is needed. |
| **Plan documents** | Searches the plan's guides and rules. | Type search words. | Matching passages with the document's name, version and date. |
| **Policy changes** | Compares two versions of the same plan document. | Choose a document and two versions. | The text that was added, removed or changed. |
| **Case queue** | Shows waiting cases and the agent's own cases. | Choose **Assign to me**, then start work, ask the customer, add a note, resolve or escalate. | The case moves to its new status, and the customer sees the answer. Notes for staff only stay hidden from the customer. |
| **Denial reviews** | Lets a person check a denial result when a customer asks for help. | Take the case, confirm or correct each detail, and write an explanation. | The customer sees the corrected details and the explanation, marked as written by a person. The insurer's decision doesn't change. |
| **Document review** | Lists values that the app read but wasn't sure about. | Confirm or correct each value. | The checked value is saved next to the original one, with the reviewer's decision. |

## 5. Administrator

Watches the service and manages the accounts. An administrator can't read documents, denial letters or conversations.

Demo account: Alex (alex.admin@example.test)

| Operation | What it does | What you do | Output |
|---|---|---|---|
| **Plan benefits** | Shows the benefits of any plan. | Type a plan code. | A table with costs, visit limits, and whether prior authorization is needed. |
| **Plan documents** | Searches the plan's guides and rules. | Type search words. | Matching passages with the document's name, version and date. |
| **Policy changes** | Compares two versions of the same plan document. | Choose a document and two versions. | The text that was added, removed or changed. |
| **Denial reviews** | Shows how the reviews of denial letters are going. | Nothing. | The list of requests with hidden member numbers. The letters themselves can't be opened. |
| **Admin dashboard** | Shows the activity in five tabs: Overview, Support operations, Knowledge gaps, Audit log and Cases. | Choose a tab and a period. In **Cases**, assign or close a case. | Numbers of cases and questions, questions the assistant couldn't answer, who did what and when, and all cases. |
| **Operations** | Shows whether the service is healthy. | Nothing, or choose **Refresh**. | Alerts, waiting and failed jobs, response times, and whether the audit log is unchanged. |
| **Users** | Shows all accounts and adds new ones. | Fill in the form for a new user, or choose **Manage** to block, unblock, reset a password or turn off two-step sign-in. | The account is created or changed at once. A blocked user is signed out. A new password is shown once and must be replaced by the user. |

## For every role

| Operation | What it does | What you do | Output |
|---|---|---|---|
| **Bell** | Shows what changed in the records you may see, such as a decision or a reply. | Click a notification. | The record it is about opens. |
| **My account** | Changes your own password and turns two-step sign-in on or off. | Click your name at the top. | The new password works at once and other sessions end. With two-step sign-in, a code from the phone is also needed. |

## How the roles work together

1. The **clinic** asks for prior authorization, and the **claims processor** approves it.
2. After the visit, the **clinic** sends the claim, or the **member** sends a bill they paid.
3. The **claims processor** pays it, asks a question, or denies it.
4. If it is denied, the **member** or the **clinic** appeals, and a second **claims processor** decides.
5. When someone needs a person, a **support agent** takes the case.
6. The **administrator** watches the service and manages the accounts.

This is an internship prototype. No real insurer or patient is connected, and no money is paid. More detail: [roles and operations in full](roles-and-operations.md).
