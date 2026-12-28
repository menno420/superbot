# 2026-12-28 — Delegated reaction forms

> **Status:** `ready`
> **Run type:** owner-directed

## Work and checks

Q-0291. Reviewed the handoff against d5297e95. Worker 206cd4ea and panel 32230f6a
were successful before this change. The new-message form sent text before the final
role check. Recheck all three submissions and the recent selection. Suppress pings
and tell staff when a post becomes public. Show the mode effect after saving.

34 focused reaction view tests passed in a Python 3.10 offline snapshot with both
changed files from the connector branch. Shell DNS was unavailable. Remote branch
search and PR lists cannot see unpublished work. See the [role certificate](../docs/planning/feature-completion/units/role.md)
for the previous live evidence. Live revocation, actual rapid clicks, dashboard copy
discard and wider AI changes remain open. No owner sign-off.

## Conversational revisions and dashboard recovery

The chat handler used to report an update even on a no-op. Keep the active editor for
unchanged requests and unresolved destinations. Support exact removal, explicit title
and description edits and numeric limits on the existing draft. No changes to model
routing, access checks or publication. All 50 offer tests passed separately after the
chat changes. Model tool selection remains unverified.

An isolated Node test of the current role-menus.js with simulated elements and confirm
responses cleared a copy only after acceptance. A second copy preserved the original.
The cause of the earlier browser timeout is unknown. The Discord library registers a
replacement after the HTTP response, but no event trace ties this to the prior retries.

## Context delta

- **Needed but missing:** delivery evidence for the two rapid clicks.
- **Pointed to but didn't need:** migrations.
- **Discovered by hand:** opening permission and final role checks left a post in between.
- **Decisions made alone:** prevent mentions in new reaction messages.
- **Flagged for maintainer:** inspect the posted message if role selection is abandoned.
- **Improvement:** test revocation at each distinct step.

## 📊 Telemetry

| Metric | Value |
|---|---|
| PRs merged this session | 0 at submission |
| CI-red rounds | 0 at submission |
| Repo-rule trips | 0 |
| New ideas contributed | 0 |
| Ideas groomed | 0 |
