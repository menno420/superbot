# tests

**Belongs here:** everything pytest runs, laid out like `disbot/`: a test for `disbot/services/x.py` goes in
`tests/unit/services/`.
**Not here:** checks that read the source without running it (`scripts/check_*.py`), or the recorded
old-versus-new comparisons (`parity/`).

| Folder | What it is |
|---|---|
| `unit/` | The tests. `unit/invariants/` holds rules that must stay true for every feature |
| `evals/` | Questions with expected answers for the AI; run with `scripts/run_evals.py` |
| `fixtures/`, `support/` | Shared data and helpers |

Run all of it with `python3.10 scripts/check_quality.py --full`.
