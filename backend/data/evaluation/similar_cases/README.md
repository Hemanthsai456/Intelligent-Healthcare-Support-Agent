# Similar-case evaluation sets (synthetic)

Written 2026-12-18 for IHSA 2.0 Phase 9, before any scoring.

| File | Cases | Groups of related cases | Unrelated cases | Use |
|---|---|---|---|---|
| `dev.json` | 28 | 10 | 8 | choosing `MIN_SCORE` and `ID_BONUS` in `app/cases/similar.py` |
| `test.json` | 32 | 11 | 10 | held-out measure; scored once with the settings chosen on `dev.json` |

Cases in the same `group` describe the same underlying issue in different words (some as the assistant's
case template, some as an agent would write them). `group: null` means no other case in the file is related.
Several hard negatives share a category but not the issue (for example, different claim inquiries).

**Frozen** before any scoring. SHA-256:

- `dev.json` e416ce38c359c51efd632ad06c95835a6b0355fb90785631014f58da123875b3
- `test.json` 6b7f3a640f21e187199a3036628a193b99690f0ffd99e4fe4d56fb2dba76fa26

Limits: written by the same team that wrote the scoring code, knowing it uses embeddings and shared claim
numbers. Small (60 cases). Related pairs that share a claim number always really are related here; real
data would include unrelated cases about the same claim.

Errata: none.
