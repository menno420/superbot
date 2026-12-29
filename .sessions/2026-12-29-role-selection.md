# 2026-12-29 — Role selection and recovery

> **Status:** `complete`
> **Run type:** manual

## Scope and evidence

Member changes share the existing member turn. Fetch fresh membership inside
that turn, reject stale picks, preflight the complete change and attempt to
undo partial Discord writes on failure. Discord cannot guarantee atomicity.
53 focused tests passed locally against the service overlay.
Integrated #2845, #2846 and #2847 for one coordinated restart. See their
cards for individual checks. CI and live release evidence belong to the
coordinator review. No provider, funding or schema changes.
