# 30 December 2026 — Disambiguate written role commands

> **Status:** `complete`
> **📊 Model:** gpt-6

## Previous-session review

The temporary grant service checks permissions and role identity after waiting. The prefix converter already picked a role by that point. The supervised coordinator observed a same-name grant without a choice. No identifying evidence is included here.

## Context delta

- **Needed but not pointed to:** Discord converts a role name before the callback. A direct callback test given a role object bypasses this decision.
- **Pointed to but didn't need:** Database, service or permission changes.
- **Discovered by hand:** Written deletion previews and reaction bindings used the same first-match conversion.
- **Decisions made alone:** Preserve unique exact names, role IDs and mentions. Read the entire final role argument. Refuse ambiguous names before lookup of the reaction message or any write. Include the role ID in successful grant and binding receipts.
- **Flagged for maintainer:** Time threshold commands use a separate legacy name-based lookup. Guard their normalized collisions too. Preserve legacy unknown-name behavior.
- **Improvement:** Exercise duplicate names in both prefix and picker paths.

## 📤 Run report

- **Did:** Thirteen isolated Python probes passed with extracted callbacks, the shared resolver and fake Discord dependencies. Covered duplicate names on all three commands, a stale ID with a numeric namesake, valid explicit ID, mention and unique name. Independent review led to additional probes for literal quoted role names, normalized time rule collisions and actor, permission or target loss during the reaction lookup. A missing guild ID in the test harness was corrected before the successful rerun. Local Python lacked discord.py. The added unit tests and full integration checks run in GitHub CI.
- **Shipped:** Branch only. No merge, worker restart or live changes by this writer.
- **Run type:** manual
- **⚑ Owner decisions needed:** Coordinator handles release clearance.
- **⚑ Owner manual steps:** none for the source checks
- **⚑ Self-initiated:** none
- **↪ Next:** Review CI and Codex findings. After an approved release use disposable namesakes, verify no changes on ambiguous names, then select the second role by ID. Compare the receipt, timer and actual membership. Cancel deletion at preview. Recheck reaction binding identity and undo test changes. The coordinator owns #2838 after release.
- **Coordination:** Claim released. Main moved during review. Integrated #2887 and retained both telemetry rows. Other work edits gateway handlers separately. Preserve all telemetry on integration. Connector search cannot confirm unpushed claims. Roll back by reverting this isolated change, with no schema changes.

## 📊 Telemetry

| Metric | Value |
|---|---|
| PRs merged this session | 0 |
| CI-red rounds | 1 expected session gate before completion |
| Repo-rule trips | 0 |
| New ideas contributed | 0 |
| Ideas groomed | 0 |
