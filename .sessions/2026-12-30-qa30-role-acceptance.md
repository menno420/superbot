# 2026-12-30 — Supervised role acceptance and integration

> **Status:** `complete`
> **📊 Model:** gpt-6

## Previous-session review

The held cloud candidate had advanced. Rechecked the latest revision, recovered the interrupted invitation as expired before play and left unrelated saves alone. Owner approved #2875 at fa5f7126. Merged as 0ada5dc2. Worker and dashboard succeeded, with a later automated dashboard and site export in #2887. Worker restored panels but reported degraded consistency. No provider changes. Posted the cumulative checklist on #2838 after deployment.

## Findings and gates

See the [role certificate](../docs/planning/feature-completion/units/role.md) for guided and second-account observations. The live checks found role identity, expiry guidance and draft interpretation defects. The delegated picker showed identical namesakes. Added existing role IDs across pages and individual staff confirmations. Extracted Python callbacks with simulated roles passed both allow/refuse orders. Follow-up review identified permission drift between clicks. Discord approvals now bind to name, ID, permissions and warning. Extracted callbacks with discord.py 2.7.1 and fake roles rejected a rename at confirmation and permission escalation at publication for both consent orders. Dashboard approval on the deployed version still uses IDs. #2892 extends the same validation to the website and prunes removed staff choices. Changes after publication require separate assessment. The first integrated suite flagged stale demo data. Updated the four demo role permission fields to match the control API and removed the client override. Final CI pending. Live AI draft only partially matched instructions. Restored AI reply mode and discarded the draft. Integrated #2891 at ca42210c after negation, limit, role label and title review. Extended restart guidance after a live expired picker had disabled controls but no recovery copy. 24 extracted rendering checks passed. Live XP import preview returned nothing, so no migration or manual XP mutation. No XP promotion verdict. Private runtime report showed commands admitted, one runtime warning on legacy moderator config and one informational warning. Baseline memberships restored. Integrated #2888 at 21b4026f and #2889 at 566668ab after independent review and revisions. Retained both telemetry entries and merged separate command and gateway changes in the role cog. No #2884 runtime. GitHub checks on #2892 are authoritative for integration. No release of these fixes yet. No schema changes. Revert this patch if needed without crossing a save boundary.

## Context delta

- **Needed but not pointed to:** Voice text chats appear separately in Finder.
- **Pointed to but didn't need:** No provider setup required.
- **Discovered by hand:** Public controls kept the old name even when counts changed. A prefix converter picked a namesake before service checks.
- **Decisions made alone:** Combine the role corrections for one eventual restart. Keep live evidence private. Remote claims cannot reveal unpushed work.
- **Flagged for maintainer:** Decide how temporary, voluntary and earned roles should interact.
- **🛠 Friction → guard:** Compare control text and IDs after a rename, including before a post is linked.
- **Grooming and new idea:** Extend existing role checks to include written grants where two names normalize identically.

Additional review covered English and Dutch role lists on revisions, including labels containing negation or roster options. 170 isolated parser cases passed with stubbed role services. Live verification remains open.

A second independent pass exercised 197 isolated parser cases after the Buttons label regression. The held candidate now incorporates #2893. Its [threshold investigation](2026-12-30-qa30-threshold-identity.md) reproduces a name collision on the old SQL. The integration preserves the ID-based removal path and both sets of PostgreSQL regressions. Confirm the new head's actual checks in #2892. No new release or owner sign-off.

Menno chose to keep published roles active and warn administrators. Integrated #2894 at 61b99e9e after independent review. An enabled administrator-only audit destination receives observed staff permission gains. Private diagnostics show current staff powers even without logging. No historical inference. Corrected the setup regression to check the actual keyword receipt. The previous combined run passed 20,297 Python checks with one assertion error and 367 skips. No new release. See #2838 for live evidence.

The owner override still governs panel entry. A separate service check limits sensitive staff warnings to guild administrators and rechecks after the asynchronous lookup. Added a regression for losing access during that lookup.

## 📤 Run report

- **Did:** Released the approved candidate and exercised role journeys · **Outcome:** partial
- **Shipped:** #2875 only. #2892 held for checks and clearance.
- **Run type:** manual
- **⚑ Owner decisions needed:** Additional release and eventual acceptance.
- **⚑ Owner manual steps:** none
- **⚑ Self-initiated:** none
- **↪ Next:** Coordinator to check candidate CI and review, active saves, exact release permission, supervised retest and remaining role matrix.

## 📊 Telemetry

| Metric | Value |
|---|---|
| PRs merged this session | 1 |
| CI-red rounds | 4 (format, demo parity, receipt assertion, permission guard) |
| Repo-rule trips | 0 |
| New ideas contributed | 0 |
| Ideas groomed | 0 |
