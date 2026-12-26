# 2026-12-26 — review of #2690–#2697 and a plan for clearer screens

> **Status:** `complete`
> **Run type:** owner-directed

- **📊 Model:** claude · opus-5.6 · low · planning and review
- **📍 Venue:** owner laptop (Windows), fresh clone. No Discord session, no live server touched.

## ⟲ Previous-session review

The follow-up session checked permissions and privacy with care and wrote down its limits. It saw three equal
`bot-logs` creates and grouped them on screen, but did not ask what a second run of the same draft does. Improvement:
when a review screen is changed, also run its apply and retry path with a fake that fails once.

## What was done

- Read the eight PRs, traced "Apply all recommended", and listed the shared visual code.
- Proved with mocks: a late draft row is lost (BUG-0037), a retry repeats everything (BUG-0038), and the unused
  before-reader looks under the wrong key.
- Wrote [the plan](../docs/planning/visual-experience-plan-2026-12-26.md) with mock-ups, and Q-0285.

## Context delta

- **Needed but not pointed to:** `preflight_operations` is tested, shown as enabled in diagnostics, and never called.
- **Pointed to but didn't need:** most of the setup-platform roadmaps.
- **Discovered by hand:** three different things are called cleanup.
- **Not covered:** nothing was checked live. The longer audits and `ownership.md` were read in part.

## 🛠 Friction → guard

`claims.ps1 -Claim` wants a full path. A bare `python` on this laptop hangs; use the test environment's own one.
Local runs need `PYTHONTZPATH`, or 29 time-zone tests fail. No guard shipped.

## 💡 Session idea

A test that lists public functions in `services/setup_*` with tests but no caller in `disbot/`. It would have found the
unused before/after comparison months ago.

## 📤 Run report

- **Did:** review, plan, mock-ups, two bug entries. No change in `disbot/`.
- **⚑ Self-initiated:** none
- **⚑ Owner decisions needed:** the four choices in the plan; each has a default.
- **↪ Next:** row 1 of the plan.

## 📊 Telemetry

| Metric | Value |
|---|---|
| New ideas contributed | 1 |
| Ideas groomed | 0 |
