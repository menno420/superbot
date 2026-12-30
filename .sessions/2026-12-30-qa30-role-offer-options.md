# 30 December 2026 — Role menu draft requests in English and Dutch

> **Status:** `complete`
> **📊 Model:** gpt-6

## Previous-session review

The coordinator observed a Dutch request yielding a generic title, unrestricted choices and no counts. An English follow-up applied only the rule. The receipt did not say which parts changed.

## Context delta

- **Needed but not pointed to:** Quote removal protects the general settings and menu tools. A requested title must survive as data without turning its words into options, role names or a destination.
- **Pointed to but didn't need:** Live provider calls, dashboard changes, database edits.
- **Discovered by hand:** The previous standalone title expression consumed a whole multi-option revision. Existing-role requests could plan new roles after an unmatched name.
- **Decisions made alone:** Handle explicit title clauses, selection rules and count choices in the existing offer. Reject conflicting recognized options and show changed fields after revision. Use the existing editor and actor-scoped draft registry.
- **Flagged for maintainer:** This handles the tested phrases, not unrestricted prose. Role extraction still depends on the offer from the model. New requests and revisions remain previews. Showing counts can expose a roster to members who can use the post.
- **Improvement:** Retest the two languages against the same disposable role IDs. Check the preview and actual saved post separately.

## 📤 Run report

- **Did:** Isolated Python simulation passed Dutch creation, English compound revision, option conflicts, quoted title isolation, count visibility and missing existing roles with synthetic inputs. Local Discord components were simulated. Independent review led to additional passing probes for pending new roles, negated and conflicting selection rules, multi-part unquoted titles and descriptions that mention a title. The combined and standalone Codex reviews prompted 13 more passing synthetic checks for negation placement, compatible selection limits and names resembling counts. Follow-up probes preserved “Ready, Set, Go” and distinguished role labels such as “Show Counts” and “Exclusive” from real options, including explicit limits and repeated count instructions. Full integration evidence belongs to CI and supervised acceptance.
- **Shipped:** Branch only. No release, AI calls, settings, provider or spending changes.
- **Run type:** manual
- **⚑ Owner decisions needed:** Coordinator handles release clearance.
- **⚑ Owner manual steps:** none for repository work
- **⚑ Self-initiated:** none
- **↪ Next:** Check final CI and Codex review. After release, verify one owner-controlled draft, unchanged role IDs, requested title, buttons, exclusive rule and counts in Dutch and English. Verify quoted instructions remain text, opposite instructions preserve the prior draft, and no new roles appear before Post. Confirm privacy from a second account. Coordinator owns #2838 after release.
- **Coordination:** Claim released. Separate from #2890, preserve both telemetry rows on integration. Connector scans cannot confirm unpushed claims. Revert this patch if necessary. No schema changes.

## 📊 Telemetry

| Metric | Value |
|---|---|
| PRs merged this session | 0 |
| CI-red rounds | Pending |
| Repo-rule trips | 0 |
| New ideas contributed | 0 |
| Ideas groomed | 0 |
