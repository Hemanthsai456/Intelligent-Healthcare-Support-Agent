# User guide

IHSA explains insurance documents and denial notices and brings in a person when something is unclear. **It uses invented data. Don't upload real personal or health information.**
It never decides about coverage, and it doesn't send anything to an insurer.

All pictures show the real app with the demo data.

[Members](#members) · [Providers](#providers) · [Support agents](#support-agents) · [Administrators](#administrators) · [Common questions](#common-questions)

## Signing in

Open the page, enter email and password, and choose **Sign in**. There is no registration: an administrator creates accounts. You are signed out after 30 minutes, or when you close the tab.
After several wrong passwords the account is blocked for a while.

![Sign-in page](screenshots/01-login.png)

## Members

### The first page

The **Assistant** opens first. Choose a suggestion or type a question about your plan or your claims. Every answer shows its sources. Answers can be shown in English, Telugu or Hindi.

![First page of a member](screenshots/02-member-home.png)

| Menu | What it is for |
|---|---|
| Assistant | Ask questions |
| My claims | Your claims, their status and what is missing |
| Plan benefits | What your plan says about a service |
| Plan documents | Search the plan documents |
| Documents | Files you uploaded and what was read from them |
| Denial help | Understand a denial |
| Support cases | Your requests to a person |

### Understand a denial

**1. Add the notice.** Choose **Denial help**, say what was denied, choose the file (PDF, PNG or JPEG, up to 10 MB and 20 pages) and select **Upload and read**. If you aren't sure what was denied, leave it at "I'm not sure".

![Adding a denial notice](screenshots/03-upload.png)

**2. Wait while it is read.** The page shows each step. A normal PDF takes about a second, a scan can take up to a minute.

![Reading a scanned notice](screenshots/04-processing.png)

**3. Check the details.** Each detail shows the page it comes from. Choose **Edit** if something is wrong. Your correction is stored beside the original. Then choose **Confirm these details**.

![Checking the details](screenshots/05-extracted-information.png)

**4. Read the explanation.** Open **Explanation** and choose **Explain this notice**. You see what happened, why, what it means and what you can do. The insurer's own words are always shown.

![Explanation in English](screenshots/06-explanation-english.png)

| Label | Meaning |
|---|---|
| Stated in the notice | The insurer wrote this |
| Stated in a plan document | A plan rule that applied on that date says this |
| Evidence found | The notice and a plan rule fit together. It doesn't mean the denial is right |
| Unclear, or needs a person | IHSA isn't sure. Ask a person |

**5. Change the language** at the top right. Quotes, names and numbers stay in the original. The Telugu and Hindi texts haven't been checked by a professional translator.

![Explanation in Telugu](screenshots/07-explanation-telugu.png)

![Explanation in Hindi](screenshots/08-explanation-hindi.png)

**6. Ask a question.** Choose a suggestion or type your own. If the notice and the plan documents don't answer it, IHSA says so.

![Questions about the notice](screenshots/09-follow-up-questions.png)

**7. Look at the evidence.** Choose a small number to open its source, then **Show this in the plan document**. The passage is marked.

![The plan document with the passage marked](screenshots/10-evidence-viewer.png)

**8. Ask a person.** Choose **Request Human Support**, check what will be shared, and choose **Send request**. A support agent can then see this notice. You get a case number, and find the answer in **Support cases** and on the notice.

**9. Find it again.** **All your notices** lists every notice with its state, languages and case.

![All notices](screenshots/12-denial-history.png)

> The page never works out an appeal deadline. It shows only what the notice says. If there is none, ask the insurer.

## Providers

The **Workspace** leads to all tasks.

![Provider workspace](screenshots/13-provider-workspace.png)

| Task | How |
|---|---|
| Look up benefits | **Plan benefits**, then choose plan and service |
| Find out what a request needs | Ask the **Assistant**, for example "What is needed for a lumbar MRI?" |
| Check whether a packet is complete | Upload the papers under **Documents**, then open **PA readiness**, choose the service and the papers, and start the check. Each point shows what was found and where, or that it is missing |
| Understand a denial you received | **Denial help**, as described for members |
| Ask a person | From an answer, a check or a notice |

"Complete" means that every listed paper was found. It isn't an approval.

You can't open member records or claims, because IHSA stores no link between providers and members. You see only what you uploaded yourself.

## Support agents

| Menu | What it is for |
|---|---|
| Case queue | All open requests |
| Denial reviews | Requests about denial notices |
| Document review | Details in shared documents that weren't read with certainty |
| Policy changes | Differences between two versions of a plan document |

### Answer a request about a denial

1. Open **Denial reviews** and choose the oldest case. You see the text of the notice only after you take the case.
2. Choose **Assign to me**, then **Start work**.
3. Compare the notice on the left with the details on the right. **Confirm**, **Correct** or mark each one as **Not in the notice**. For a correction, give the page and copy the printed words.
4. If something is missing, choose **Ask the customer for documents or information**.
5. **Write an explanation for the customer** in plain words. It is shown as written by a person.
6. Choose **Resolve**. The box "Before this case can be resolved" shows what is still open. If you can't solve it, choose **Escalate**; an administrator assigns it again.

![Reviewing a denial notice](screenshots/11-human-review.png)

You can't change the insurer's decision, and shouldn't promise one. When the case ends you no longer have access to the notice.

## Administrators

![Administrator page](screenshots/14-admin-dashboard.png)

| Page | What it is for |
|---|---|
| Admin dashboard | Numbers about cases, answers and documents, gaps in the plan documents, audit log, assigning cases |
| Operations | State of the service: jobs, warnings, response times, whether the audit log is intact |
| Users | See all accounts and create members, providers and support agents. Accounts can't be changed or blocked in the app |
| Plan documents, Policy changes | Look at the documents and their versions |
| Denial reviews | The list of reviews with masked member numbers. You can assign them, but not read notices |

![Operations page](screenshots/15-operations.png)

You can't open conversations or uploaded documents. New plan documents are added with a script, see [setup](setup-and-deployment.md).

## Common questions

| Question | Answer |
|---|---|
| Why does it say "unclear" although the notice gives a reason? | IHSA knows only certain ways of saying it. It shows the original words and suggests a person |
| My notice opened an older one | You uploaded the same file again |
| "This page can't be read" | Upload a sharper scan |
| How long are my files kept? | 30 days by default. You can delete them earlier |
| Can I speak my question? | Yes, with **Speak**, if the server has the speech model. Check the text before sending it |
| Is the explanation official? | No. Only the notice and your insurer are |
