# Browser tests (Playwright)

`flagship.spec.ts` walks the IHSA 2.0 flagship demo through the real UI, in order, against one fresh
synthetic database:

1. Priya (member) asks *"Why is my request still pending, and what information is missing?"*: her own claim,
   the claims guide cited, the specialist steps shown, no approval or denial wording; *My claims* lists only
   her claims.
2. Phase 8 fixes a member would notice: a claim picked by status ("denied") and by visit date ("May 9"), and an
   approval-prediction question answered without a prediction.
3. Jordan (provider) uploads and analyzes two sample documents, then creates a lumbar MRI readiness checklist
   that links evidence and leaves the judgement item to a person.
4. A request for a person offers a support case; cancelling creates nothing, confirming creates one.
5. Sam (support agent) finds the case in the queue as a claim inquiry and takes it; Alex (admin) sees
   `SUPPORT_CASE_CREATED` and `SUPPORT_CASE_ASSIGNED` in the audit log.

`phase2-denials.spec.ts` then uploads synthetic denial notices (text, scan, conflicting, not a notice, damaged),
corrects and confirms one, and hands one to a support agent. Set `E2E_SCREENSHOTS` to a folder to save its screens.

`phase4-explanations.spec.ts` has one of those notices explained in three languages, opens a source on its page, asks
questions, and sends it to a support agent. It needs the notices from the Phase 2 file, so run them together.

`phase5-workflows.spec.ts` walks the five customer scenarios (success, no reason, unreadable scan, conflict, someone else's
notice), then the history, phone, tablet and desktop sizes in Hindi, and the administrator and provider views. It uploads its
own notices, so it also runs alone: `npx playwright test phase5`.

Every screen visited is also scanned with axe-core for WCAG 2.1 A/AA violations.

## Run it

The suite needs its own backend on port 8720 with a freshly seeded database (it creates cases and uploads,
so reuse a database only for debugging). From `backend/`, with local PostgreSQL running:

```powershell
.venv\Scripts\python.exe -m scripts.benchmark_final prepare --name e2e --port 8720 --cors-origin http://localhost:5173
```

Then from `frontend/` (Playwright starts the Vite dev server itself, pointed at that backend):

```powershell
npm run e2e
```

Stop the backend afterwards:

```powershell
.venv\Scripts\python.exe -m scripts.benchmark_final stop --name e2e
```

- Browser: the installed Google Chrome (`channel: "chrome"`); set `E2E_CHANNEL` to use another installed
  channel, or run `npx playwright install chromium` and set `E2E_CHANNEL=chromium`.
- Backend URL: `E2E_API_BASE_URL` (default `http://127.0.0.1:8720/api/v1`).
- Password: the synthetic accounts' seed password, from `E2E_PASSWORD` or `SEED_USER_PASSWORD` in
  `backend/.env`. It is never printed.
- Report: `e2e-report/index.html`; traces and screenshots of failures in `test-results/` (both git-ignored).

Not covered: the assistant's Telugu and Hindi views, the staff readiness review screens, and any browser other than Chrome.
