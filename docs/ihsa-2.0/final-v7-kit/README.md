# Writing the end-to-end held-out set `final_v7` (IHSA 2.0 Phase 16)

This kit is for the person writing the next held-out set, someone who did **not** build Phases 13–15. The set
measures, end to end, how well IHSA types documents, finds their fields and builds readiness checklists when
**both the titles and the labels** are worded in ways the system has never seen.

All content is synthetic. Do not use real people, real patients, real providers or real organisations.

## 1. What makes the test fair

- **Write in your own words.** Imagine the forms, letters and reports a clinic might really send, and word each
  title and label as that clinic would. Don't copy wording from the earlier sets (`backend/data/evaluation/
  final_v1` … `final_v6`). You may open one of them **only to see the file format**.
- **Don't look at how the system works**: `backend/app/documents/` (classifier, fields, similarity) and
  `backend/data/documents/classifier_examples.json`. If you know the rules, you can't help writing towards or
  against them.
- **Don't run IHSA on your documents** before handing the set over. The point is that nobody tunes against it.
- **Write the expected answers by hand**, as a careful reader of each page would, then check them with the
  checker (§6).

## 2. Size and mix

About 20 uploads, 4–6 packet-only documents and about 10 packets:

- All ten document types at least once. At least **4 request forms, 4 referrals and 4 clinical notes**, because
  those decide the checklists.
- **Unfamiliar titles and labels together** on most documents, for example a request form whose title, member
  label and NPI label are all new. Some layouts other than "Label: value": a letter with the facts in sentences, a
  short table, a label on one line and its value on the next.
- **Traps you think a careful person would get right but a program might not**: a note that mentions a referral,
  a report whose title says "consultation", a letter that is a referral without saying "referral", and so on.
- **Two decoys** that are not health documents but look like one (type `UNRECOGNIZED`, no fields).
- **One scanned page** (`"render": "scan"`) and **one exact duplicate** (`"exact_duplicate_of"`).
- Packets: some that should be complete apart from the manual review, some missing a document (no referral, no
  note), one referral outside the 30-day window, and one contradiction (two documents naming different members).

## 3. Synthetic data you can use

- **Members:** `SYN-M-000001`, `SYN-M-000002`, `SYN-M-000003`.
- **Claims:** member 1 `SYN-CLM-2026-000101` … `000105`; member 2 `SYN-CLM-2026-000201` … `000203`; member 3
  `SYN-CLM-2026-000301`, `000302`.
- **Procedure codes** (the only ones the system knows): `SYN-PROC-MRI-LUMBAR` (lumbar spine MRI),
  `SYN-PROC-PT-EXTENDED` (extended physical therapy), `SYN-PROC-CARDIAC-CABG` (heart bypass surgery).
- **Provider NPIs:** any 10-digit number you make up. Provider names: made up, e.g. "Dr. Nora Fell".
- Mark organisation names "(synthetic)" if you like; it is not required.

## 4. File format

Copy `documents.template.json` from this folder and replace its contents. Each document has:

- `id`: unique, e.g. `V-01`; packet-only documents e.g. `W-01`; packets e.g. `Z-01`.
- `render`: `text` (a normal PDF), `scan` (an image, read by OCR), or `alt` with `same_text_as` (the same text
  in a different layout, a near-duplicate).
- `type`: one of the types in §5, or `UNRECOGNIZED` for a decoy.
- `pages`: a list of pages, each a list of lines exactly as they appear.
- `fields`: what a careful reader finds, `"field_name": ["value", page]`, in the normalised form below. Leave a
  field out if the page doesn't state it.

### Normalised values

- Dates: `YYYY-MM-DD`, whatever the page shows ("April 2, 2027" → `2027-04-02`; numeric dates are read as
  month/day/year).
- Amounts: digits with two decimals, no `$` or commas (`$1,175.00` → `1175.00`).
- Durations: number, space, unit (`6 weeks`, `4 months`, `10 days`), even if the page says more ("6 weeks of
  physical therapy" → `6 weeks`).
- Names: as written on the page, including "Dr." and any "(synthetic)" or ", PT".
- Text fields (procedure description, rationale, medication, referred service): the value as written.

## 5. Document types and their fields

| Type | Fields |
|---|---|
| `PA_REQUEST_FORM` | `member_number`, `procedure_code`, `procedure_description`, `requested_service_date` (date), `ordering_provider_name`, `ordering_provider_npi` (10 digits), `facility_name`, `conservative_therapy_duration` (duration), `supporting_rationale`, `request_date` (date) |
| `REFERRAL_LETTER` | `member_number`, `referring_provider_name`, `referral_date` (date), `referred_service` |
| `CLINICAL_NOTE_SUMMARY` | `member_number`, `note_date` (date), `author_name` |
| `CLAIM_SUPPORT_LETTER` | `member_number`, `claim_number`, `letter_date` (date) |
| `ITEMIZED_BILL` | `member_number`, `claim_number`, `provider_name`, `service_date` (date), `total_amount` (amount) |
| `PRESCRIPTION` | `member_number`, `prescriber_name`, `prescription_date` (date), `medication` |
| `LAB_REPORT` | `member_number`, `collection_date` (date), `ordering_provider_name`, `report_date` (date) |
| `DISCHARGE_SUMMARY` | `member_number`, `admission_date` (date), `discharge_date` (date), `attending_name` |
| `MEDICAL_REPORT` | `member_number`, `report_date` (date), `author_name` |
| `INSURANCE_FORM` | `member_number`, `claim_number`, `signature_date` (date) |

A "request form" is a provider asking the plan to approve a service before it happens; a "claim support letter"
explains a service already given; an "insurance form" is filled in and signed by the member.

## 6. Packets and their expected checklists

A packet is a procedure plus the documents submitted for it. For each requirement, write the status a person
would give from the expected types and fields:

| Procedure | Requirements |
|---|---|
| `SYN-PROC-MRI-LUMBAR` | `REQ-MRI-01` requested service date present · `REQ-MRI-02` NPI present (10 digits) · `REQ-MRI-03` conservative therapy duration present · `REQ-MRI-04` member number present · `REQ-MRI-05` a referral letter is included · `REQ-MRI-06` rationale reviewed by staff |
| `SYN-PROC-PT-EXTENDED` | `REQ-PT-01` member number present · `REQ-PT-02` referral dated 0–30 days before the request date · `REQ-PT-03` a clinical note is included · `REQ-PT-04` visit history reviewed by staff |
| `SYN-PROC-CARDIAC-CABG` | `REQ-CABG-01` member number · `REQ-CABG-02` requested service date · `REQ-CABG-03` NPI (10 digits) · `REQ-CABG-04` medical therapy duration (`conservative_therapy_duration`) · `REQ-CABG-05` a referral letter · `REQ-CABG-06` a clinical note · `REQ-CABG-07` rationale reviewed by staff |

Statuses:

- `SATISFIED`: the field is present in at least one document and all documents that have it agree (and the NPI
  and member number have the right format); or the document type is in the packet.
- `MISSING`: no document has it, or no document of that type. (If the packet has no document of that type but
  does contain a decoy, the item is `NEEDS_MANUAL_REVIEW`: a person must check the unrecognised document.)
- `NEEDS_MANUAL_REVIEW`: values disagree between documents, a value has the wrong format, the referral is outside
  the 30-day window, and always for the "reviewed by staff" requirements.
- Overall: `DOCUMENTATION_INCOMPLETE` if any item is MISSING; otherwise `MANUAL_REVIEW_REQUIRED` (every
  procedure has a staff-review item, so `DOCUMENTATION_APPEARS_COMPLETE` will not occur).
- `contradictions`: list planted ones, e.g. `{"kind": "VALUES_DIFFER", "field": "member_number",
  "requirement": "REQ-MRI-04"}`. Also avoid unplanned ones: a referral dated after the request, or a request date
  after the requested service date.

## 7. Check the file

From the `backend` folder:

```
.venv\Scripts\python.exe -m scripts.check_eval_set path\to\documents.json
```

It checks the format, field names and normalised values. It works out every checklist with the system's own
readiness rules from **your** expected types and fields, and tells you where that differs from what you wrote.
It also counts titles and labels that already appear in earlier sets. It does **not** run the classifier or the
field extractor, so it can't tell you how IHSA will score. Fix every error. Read the warnings and fix any that
aren't on purpose: a value that doesn't appear on the page, an unlisted contradiction, a repeated title.

## 8. Hand-over and measurement

1. Send the finished `documents.json` to Aditya. Don't commit it yourself; the repository's commits are made by
   Aditya's account.
2. Aditya saves it as `backend/data/evaluation/final_v7/documents.json`. Its SHA-256 is recorded in a README, and
   it is committed and pushed **before any run**.
3. The person measuring runs only `check_eval_set --quiet` (counts, no content) and the benchmark. The set's
   content is not read before both runs are finished.
4. Runs, each on a fresh database with the same seed: **before Phases 13–15** (commit `646f9b1`, Phase 12),
   **after Phase 13** (`d100368`), **after Phase 14** (`d8194d3`) and **after Phase 15** (current), with
   `benchmark_final.py run --set final_v7 --sections documents,readiness,security`. Each version runs from its own
   clean git worktree. All four results are reported, including failures. Labels are never changed after scoring;
   mistakes found later go in an errata list in the set's README.
