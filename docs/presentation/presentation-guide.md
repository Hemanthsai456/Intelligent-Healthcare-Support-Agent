# Presentation guide

[`IHSA-Presentation.pptx`](IHSA-Presentation.pptx) has 28 slides with speaker notes. With all slides and the demonstration it takes about 45 minutes.

**Only 25 minutes?** Show slides 1, 4, 7 to 14, 23, 26 and 27, and then the demonstration. Keep the others for questions.

**Say this at the start:** independent case study, invented people and plans, a simulated insurer, not an Evernorth product.

**Before you present:** add your mentor's name on slide 2.

## What to say

| Slide | Title | Say |
|---|---|---|
| 1 | Title | Introduce the project and the team: a working prototype of health-insurance operations with an assistant, built as an Evernorth internship case study with invented people and plans. |
| 2 | Team | Team members, mentor and a one-line description of the project. |
| 3 | Table of contents | The sixteen parts of the presentation. New since December: parts 5 to 8. |
| 4 | Project overview | Say the three points: it does the insurer's daily operations, it explains them, and people decide. The numbers are from the current build, January 2, 2027. |
| 5 | Problem statement | Two real kinds of questions. The information exists, but it is scattered, and a wrong answer is costly. |
| 6 | Project objectives and scope | The scope: every operation works, but with invented people and a simulated insurer. The AI never decides. |
| 7 | User roles | New is the claims processor: the insurer's side, and the only role that can approve, pay or deny. There are two such accounts because the person who denied a claim can't decide its appeal. |
| 8 | From request to decision | This is the heart of the new version. Follow one MRI from left to right. Every step is saved in a history that can't be changed. |
| 9 | Prior authorizations | Left, the clinic's request. Right, the insurer's page: the checks are facts from the records and decide nothing. The member follows the request and sees the valid dates. |
| 10 | Claims | The insurer enters the allowed amount and the member's share. The member sees what was billed, what the plan paid and each step. Members can also send in a bill they paid themselves. |
| 11 | Appeals and changes | Try to decide an appeal as the person who denied the claim: the buttons are missing, and the server refuses it too. The app shows no appeal deadline here because the claim record doesn't hold one. |
| 12 | Denial explanations | The member uploads the letter, checks the details that were read, and gets the explanation. If the reason isn't clear, the app says so and offers a person. It shows only a deadline that is printed in the letter. |
| 13 | Notifications and accounts | The bell checks every 10 seconds and never tells you about your own action. The administrator can block a user or give a temporary password that works for 24 hours. The key in the picture belongs to a deleted test account. |
| 14 | Bills and records as PDF | The clinic uploads a bill and the form is filled in from it; a person checks it before sending. Everyone downloads plain PDFs. FHIR stays in the background for other computer systems, tested with our own files only. |
| 15 | System architecture | One service, one database. New at the top: insurance operations. Background work runs in a separate worker. Claude is optional and only phrases content that was already verified. |
| 16 | Supervisor and specialist agents | Walk through the flow on the left; the screenshot is the real 'How this answer was made' panel. |
| 17 | RAG architecture | Five steps from question to cited answer. The evidence gate is what lets the assistant say 'I couldn't find this' instead of guessing. |
| 18 | Document AI 2.0 | Pages never leave the machine: OCR runs locally. Values are checked for format, and anything uncertain is routed to a reviewer. |
| 19 | Evidence-linked authorization readiness | Readiness is not approval. Each item links to the exact evidence, so a reviewer can check it quickly. |
| 20 | Human support, security and reliability | Three pillars that make the assistant safe to use: people decide, the server enforces, and operations are visible. |
| 21 | Technology stack | Everything runs on one machine with open-source parts. Claude is optional and never makes decisions. |
| 22 | Evaluation: assistant and documents | Before and after the Phase 8 fixes, on a held-out set written before any fix. We report what did not improve as well: document classification and overall readiness status stayed the same. |
| 23 | Evaluation: denial explanations | Say the weak number first: 26 of 75 reasons exactly right. The rest is reported as unclear and goes to a person; no wrong reason was given. This is the strongest point about honest testing. |
| 24 | Product walkthrough: member | Screens from the real application, captured from the end-to-end demo. |
| 25 | Product walkthrough: staff and admin | Screens from the real application, captured from the end-to-end demo. |
| 26 | Limitations and future enhancements | We report the weak spots openly, and each one maps to a next step. |
| 27 | Conclusion | Three takeaways, then what comes next. |
| 28 | Thank you | Thank the audience and invite questions. |

## Demonstration, about 8 minutes

Before: start the database, backend and page as in [setup](../setup-and-deployment.md). Open two browser windows, one of them private, so that two people can be signed in at once. For step 1, use `backend/data/samples/documents/pa_request_mri_complete.pdf`. All accounts end in `@example.test`.

| Step | Sign in as | Do | Say |
|---|---|---|---|
| 1 | `jordan.provider` | **Prior authorizations**, **New request**: member `SYN-M-000001`, today's date, MRI, a reason and the PDF. **Send request** | "The clinic asks before the service" |
| 2 | `morgan.processor` | **Prior authorizations**, open the request, **Start review**, **Approve**, check the two dates, **Confirm approval** | "The checks are facts. The person decides" |
| 3 | `jordan.provider` | **Claims**, **New claim** for the same member, date and service | "The approval number is filled in by itself" |
| 4 | `morgan.processor` | **Claim processing**, open the claim, **Start processing**, **Deny** with the reason "Requested information was not received" and a message | "The member sees this within about 10 seconds" |
| 5 | `priya.member` | Open the bell, then the denied claim, **Appeal this denial** | "The member can question the decision" |
| 6 | `riley.processor` | **Appeals**, **Start review**, **Overturn and pay** with two amounts and a message | "Morgan can't do this, because Morgan denied the claim" |
| 7 | `priya.member` | **Denial help**: upload `backend/data/samples/denials/prior_authorization_denial.pdf`, **Confirm these details**, open the **Explanation** tab, **Explain this notice**, then choose తెలుగు or हिन्दी at the top right | "Every statement has a source" |
| 8 | `priya.member` | **Assistant**: "Why is my claim SYN-CLM-2026-000101 still pending?" | "The answer comes from the record and the guide" |

If something fails, use slides 9 to 14: they show the same steps.

## Likely questions

| Question | Short answer |
|---|---|
| Is this connected to a real insurer? | No. A person signed in as claims processor plays the insurer, and no money is paid |
| Does the AI approve or deny? | No. Only a signed-in claims processor does, and the server checks this |
| Is this ChatGPT? | No. By default no language model writes the answers. Claude can be connected, but we haven't tested it live |
| Why only 26 of 75 reasons? | Rules know phrases. Other wording is reported as unclear and goes to a person. No wrong reason was given |
| Is the FHIR part certified? | No. It is tested with a FHIR library and our own files, not with the official validator |
| Is it HIPAA compliant? | We built common protections, but nobody has assessed it, so we make no claim |
| Can it handle many users? | Not tested. We tried five at once on one PC |
