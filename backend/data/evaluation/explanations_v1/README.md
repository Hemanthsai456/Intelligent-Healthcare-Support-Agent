# explanations_v1

53 synthetic denial notices with 68 questions, used to measure Phase 4 (explanations and answers).

| File | Use |
|---|---|
| `dev.json` (13 notices, 13 questions) | Development. Its labels were corrected while the code was being fixed |
| `test.json` (40 notices, 55 questions) | Written after the code was frozen. SHA-256 `8d68b6bcb2c40f81d92baa20690f16c868f5df0e9944fedb830ad1f288875efd` |
| `test-first-run.json` | **The result to quote** |
| `test-after-fixes.json` | The same items after their errors had been seen and fixed: a regression check, not a measurement |

Test labels were not changed after scoring, including the ones that turned out to be too narrow.

The author of the system wrote the notices and the labels. No independent person, insurance specialist or native speaker
of Telugu or Hindi has reviewed them.

Run from `backend/`: `python -m scripts.evaluate_denial_explanations --set dev|test`. It uses its own database and removes it
afterwards.
