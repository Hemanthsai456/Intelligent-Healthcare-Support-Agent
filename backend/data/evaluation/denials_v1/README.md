# denials_v1

84 synthetic denial notices used to measure Phase 3 (reason categories, retrieval, evidence status).

| File | Use |
|---|---|
| `dev.json` (24) | Development: rules and settings were chosen on it |
| `test.json` (60) | Written before the pipeline ran on it. SHA-256 `2690ab03dcec2fdd56e9633df12c30e74099cc53d0e9a9f74c93e7c8bf12ce9b` |
| `test-first-run.json` | **The result to quote.** The code was frozen before this run |
| `test-after-fixes.json` | The same items after their errors had been seen and fixed: a regression check, not a measurement |

`relevant` lists the passages a correct answer should cite, as `document_key@version#start of the section heading`.
Labels were not changed after scoring, including the ones that turned out to be too narrow.

The author of the rules and the policies also wrote these notices, so they are easier than real ones.

Run from `backend/`: `python -m scripts.evaluate_denial_evidence --set dev|test`, or `--chunks` to compare chunk sizes.
It uses its own database and removes it afterwards.
