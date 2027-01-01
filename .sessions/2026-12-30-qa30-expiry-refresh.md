# Batch rewards after temporary expiry

> **Status:** `complete`
> **📊 Model:** gpt-6

## Context delta

- **Needed but not pointed to:** Both batch callers take a guild member snapshot. A timer can disappear before that snapshot reflects the removal.
- **Pointed to but didn't need:** Production state and account access.
- **Discovered by hand:** On fa5f7126 the time planner and both XP stacking modes planned zero grants for a stale holder after deletion, one with the timer still present and one with fresh membership.
- **Decisions made alone:** Limit fresh reads to members affected within one sweep interval. No persistent entitlement changes.
- **Flagged for maintainer:** A longer gateway delay, a failed read or a later permission or exemption change may require another check.
- **Improvement:** Exercise both batch paths with a delayed gateway event.

## 30 December · Guided baseline before #2875

Worker and panel ef504f50. The owner and ordinary member independently checked the original invitation and private history. The lobby expired before play, with no turn to resume. Two existing menus remained available. Authenticated owner dashboard links, role IDs and pick modes matched the posts. The member opened both rosters privately. Each matched the two profiles and the owner's role lookups. The exclusive dropdown showed one holder per role. The shared buttons still showed zero and two. No assignment or post changed. Repeat after release, including a real selection on each post, then compare both profiles and the independent observer. Recovery alias QA30-A. No live verdict on either candidate or owner assessment.

## Handoff

- **Did:** Follow-up #2884 to held #2875. No merge or deployment. Windows PowerShell isolated pure planner probe with synthetic data. Delegated follow-up verified extracted daily, stacked and single XP planners against one stale cached role and one failed REST read. Confirmed all-failed import reporting and marker expiry during the first lookup. The first harness omitted the time planner's return line. Corrected the extraction and reran all five probes successfully. No live evidence for the batch fix.
- **Run type:** manual, isolated Python 3.13 fixtures. GitHub Codex review found no major issues at b78f7b05. Independent review and Codex receipt 8217566813 found no major issues on 069d827d. A test-only follow-up isolates markers across event loops and checks overlapping invalidations. Both extracted batch tests and the callback ordering probe passed with discord.py 2.7.1 and fake storage and resolution. Full quality CI targets main and has not run on this follow-up. The conflict guard alone is insufficient for release.
- **⚑ Owner decisions needed:** Release clearance after supervised recovery.
- **⚑ Owner manual steps:** Decide release of the original reviewed candidate separately.
- **⚑ Self-initiated:** none
- **↪ Next:** Claim released. Review and CI on the follow-up, then check disposable temporary expiry followed by a daily role check and opt-in XP import. Confirm both roles and timer rows. Keep #2838 unchanged until release.

## 📊 Telemetry

| Metric | Value |
|---|---|
| PRs merged this session | 0 |
| CI-red rounds | 0 observed, full suite pending |
| Repo-rule trips | 0 |
| New ideas contributed | 0 |
| Ideas groomed | 0 |
