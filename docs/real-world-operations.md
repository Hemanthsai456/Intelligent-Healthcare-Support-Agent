# Real-world operations: what is built and what comes next

The goal is a working prototype with the same operations as a real claims and support system. All data is invented, the insurer is simulated by a signed-in person, and no real payment is made.

| Operation in real life | In this prototype | Status |
|---|---|---|
| Check a member's coverage before a claim | Provider → Claims → New claim | Built |
| Submit a claim | Provider → Claims | Built |
| Submit a bill you paid yourself | Member → My claims → Submit a claim | Built |
| Correct or cancel a claim before the decision | Whoever sent it: Member → My claims, or Provider → Claims | Built. A paid claim can't be changed or taken back |
| Process a claim: ask, pay or deny | Claims processor → Claim processing | Built |
| Follow a claim and see the payment split | Member → My claims (updates by itself) | Built |
| Understand a denial | Member → Denial help | Built |
| Ask a person for help | Support cases, Case queue | Built |
| Check paperwork before a prior authorization | Provider → PA readiness | Built |
| Request a prior authorization, with documents | Provider → Prior authorizations → New request | Built |
| Decide a prior authorization: ask, approve for a period, or deny | Claims processor → Prior authorizations | Built |
| Follow a prior authorization | Member → Prior authorizations (updates by itself) | Built |
| Check a claim against the approval | Claims processor → Claim processing → Record checks | Built |
| Attach documents to a claim or request | Provider attaches; claims processor opens them | Built |
| Appeal a denied claim, with documents | Member → My claims, or Provider → Claims → the denied claim → Appeal this denial | Built |
| Decide an appeal: ask, overturn and pay, or keep the denial | A claims processor who did not deny it → Appeals | Built |
| Tell people when something changes | The bell at the top of every page: claims, authorizations, appeals and support cases | Built, inside the app only |
| Block or unblock a user | Administrator → Users → Manage | Built |
| Change your password, turn on two-step sign-in | Anyone → their name at the top → My account | Built |
| Get back in after forgetting a password | Sign-in page → Forgot your password? → the administrator gives a temporary one | Built, without email |
| Read uploaded documents | Documents, Document review | Built |
| Manage users, watch the service, audit log | Administrator | Built |
| Exchange data in the health standard format ([FHIR](fhir.md)) | For other computer systems only, at `/api/v1/fhir`. People get PDFs: any claim → Download this claim (PDF); Provider → Claims → Import a bill (PDF) | Built. No outside system is connected |
