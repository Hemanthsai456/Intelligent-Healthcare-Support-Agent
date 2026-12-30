# denials_v3: 75 more notices, written after the rules were frozen

Synthetic. Phase 7 (2026-12-30). SHA-256 of `test.json`: `4c32f3fc705d467785c1ba33b51bd2ec2f8c80dbf48c280b379b5466f43fd1bc`

- `test-first-run.json`: 26 of 75 exact. No notice got a wrong category; every miss was called unclear and sent to a person
- `similarity-experiment.json`: what the embedding model would add (an experiment, not in the application)

A few general phrases were added to the rules after this run (34 of 75 since). The set is therefore no longer unseen:
the next measurement needs a new one.

Run: `python -m scripts.evaluate_denial_evidence --data denials_v3 --set test`
