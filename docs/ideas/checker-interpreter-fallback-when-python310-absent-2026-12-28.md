# Docs-tooling interpreter fallback when `python3.10` is absent

> **Status:** `ideas` — captured by the band-#2790 reconciliation pass (2026-12-28, Q-0107, Q-0089).
> **Partially shipped 2026-12-29 (band-#2820 pass):** the Quick-reference half landed — a
> `.session-journal.md` ⚡ row now tells the next agent the docs checkers run fine under 3.11 and only
> the CI-parity tools are 3.10-pinned. The optional `PY=$(command -v python3.10 || command -v python3)`
> shim in the scripts is still open.
> **Subsystem:** operations / agent-workflow (the docs tooling + journal Quick reference).
> Source code and binding contracts win over anything here.

## The friction this pass hit

Every house instruction — `.claude/CLAUDE.md` § "Match CI exactly", the `.claude/rules/*`, the journal
Quick reference, and this routine's own saved prompt — pins checker invocation to **`python3.10 -m …`**
and **`python3.10 scripts/…`**. That pin is correct *for the CI-parity tools* (black / isort / ruff /
mypy / pytest), where a different interpreter produces silent false negatives (the PR #338 trap).

But this reconciliation routine runs in a **cloud container that ships only `python3.11`/`3.12`/`3.13`,
no `python3.10`**. Every documented `python3.10 scripts/check_*.py` command fails with
`python3.10: command not found`. The pass only proceeded because the agent noticed and fell back to
`python3.11` — which is safe here, because the **docs tooling is pure stdlib** (`check_docs.py`,
`check_current_state_ledger.py`, `check_dashboard_data.py`, `export_dashboard_data.py`) and version-
insensitive, unlike the CI-parity tools. A less careful run would have reported the whole pass blocked,
or — worse — skipped the checkers and shipped unverified.

## The idea

Make the **docs-only tooling resilient to a 3.10-absent environment**, and say so where the next agent
reads it:

1. **A one-line Quick-reference note** (journal + `autonomous-routines.md` STEP 2): "the docs checkers
   (`check_docs`, `check_current_state_ledger`, `check_dashboard_data`, `export_dashboard_data`) are
   pure stdlib — run them under any `python3.11+` when `python3.10` is unavailable; the `python3.10`
   pin binds only the CI-parity tools (black/isort/ruff/mypy/pytest)."
2. **Optionally a tiny `scripts/_py.sh` shim** (or a `PY=$(command -v python3.10 || command -v python3)`
   preamble the routine prompts use) so the documented command literally runs in either environment,
   instead of relying on each agent to improvise the fallback.

Coordination/doc fix with an optional shim — **not** a new checker. Keep it disposable (Q-0105): delete
if the container later ships `python3.10` and the pin becomes literally runnable again.

## Why it's worth having

The reconciliation and dispatch routines are the parts of the workflow **most likely to run headless in
this exact container**, and they lean hardest on the checkers. A single documented fallback converts a
"whole pass looks blocked" failure mode into a known, safe one-liner — the same "enforce/clarify, don't
make the next agent re-derive it" instinct as Q-0132/Q-0194. It also removes a quiet incentive to skip
the checkers (the #763-class false-green risk) when the pinned command won't run.
