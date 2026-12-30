# denials_v2: 102 denial notices in new wording

Synthetic. Written in Phase 7 (2026-12-30) before the rules were changed, hashed, and scored once.

- `test.json`: the set, SHA-256 `3b31e313755889d9985a8e3281f38799775dce678064acd1e2b551fa9832e52b`
- `test-first-run.json`: the result to quote: 33 of 102 notices with exactly the right categories
- `test-after-fixes.json`: 102 of 102, but the rules were changed with these sentences in view. It only shows nothing broke

Run: `python -m scripts.evaluate_denial_evidence --data denials_v2 --set test`
