# 2027-01-01 — Role choices for members who just joined

> **Status:** `in-progress`
> **📊 Model:** sonnet-5

## Context delta

- **Needed but not pointed to:** None.
- **Pointed to but didn’t need:** None.
- **Discovered by hand:** The same posted menu worked once a worker restart had reloaded the member cache.
- **Decisions made alone:** Match join times within one second, and log the difference.
- **Flagged for maintainer:** A fresh join on the fixed worker still has to be tried. The held role stack adds more exact comparisons and should use the same helper.
- **🛠 Friction → guard:** `tests/unit/utils/test_membership.py` and the `join_drift` menu case.

## Verification

The new menu case fails without the fix. Role, view and invariant tests show the same 20 failures with and without the change on Windows.
