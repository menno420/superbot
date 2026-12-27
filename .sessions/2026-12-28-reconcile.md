# 2026-12-28 — SuperBot documentation catch-up

> **Status:** `complete` — navigation and planning batches only. Reconciliation remains open.
> **Run type:** manual · owner-directed reconciliation
> **📊 Model:** GPT-6 · docs-only
> **📍 Venue:** cloud GitHub connector and selective scratch files, no owner device or live services.

## ⟲ Previous-session review

The [August pass](2026-08-10-reconcile.md) recovered two late merges. Keep its merge-date
cross-check. Its frozen backlog assumption expired. [Session review](2026-12-27-session-review.md)
correctly separated deployment from activation. A green check still missed two matcher regressions.

## 1. Scope and disposition

One review from #2393 through #2751, followed by our navigation PR #2752.
GitHub search split by merge date to stay below the result cap, checked against
[the grouped ledger](../docs/current-state-archive.md#catch-up-through-27-december-2026).
Twelve cadence boundaries from #2400 through #2730. A PR number gap is not a merge.

| At the product snapshot | Evidence and action |
|---|---|
| 320 merged since #2393 | 46 August including #2395 and 42 generated refreshes, 274 December. Grouped by subject. Source and acceptance review targeted below. |
| 30 closed without merge | #2397–#2402, #2447–#2449, #2451–#2469, #2713 and #2724. Excluded from delivery. |
| Six open | Historical Code Quality success on each, connector returned mergeable false. No release authorization here. |
| #2727 and #2729 | Preserve the separate release-record hold and Welcome draft. Compare the record with #2748 before retaining unique evidence. Reconcile telemetry, preview versus saved value and real joins before a separate release decision. |
| #2733, #2734, #2735 and #2740 | Keep the three source drafts held for combined review only. Preserve migrations 138–140. See [AI checks](../docs/operations/ai-operator-handoff.md#what-the-ai-review-established). |
| #2746–#2751 and open PR review threads | Two findings on #2750 reproduced on main. [BUG-0040–0043](../docs/health/bug-book.md) distinguish those, a prior matcher miss and a History race by inspection. No runtime edits. |

Reviewed the complete idea index and screened 258 underlying records by badge and body signals.
[Selected dispositions](../docs/ideas/README.md#dispositions-reviewed-28-december-2026) preserve approval gates.
Reviewed sections across indexed active designs, 16 parked designs and five wishes designs.
Screened 20 historical plans still in place and 26 archived records. Source tracing was selective,
not certification of each proposal. See [platform findings](../docs/audits/platform-2026-12-28.md)
and [planning capacity](../docs/roadmap.md#the-next-development-band). Second reviewers checked
navigation, queue, evidence labels and owner order. Moved sections 19–35 verbatim to the owner
archive and redirected Q-0017. Router count 293 to 214, open count 11 unchanged, next Q-0291.
The parser leaves many free-form answers unclassified. Read actual answers.

## Context delta

- **Found by hand.** The [August navigation design](https://github.com/menno420/fleet-manager/blob/main/docs/planning/2026-08-10-repo-navigation-plan.md)
  favors short paths. The [redirect](https://github.com/menno420/fleet-manager/blob/main/docs/planning/2026-08-30-fresh-start-redirect.md)
  retains a required reading order. The [September diagnosis](https://github.com/menno420/fleet-manager/blob/main/docs/planning/2026-09-04-superbot-rebuild/04-root-cause.md)
  warns about feature work spread across unrelated files and tests over empty populations. Applied in place.
- **Useful.** The #2748 startup route, dated acceptance cards and [historical procedure](../docs/operations/autonomous-routines.md#routine-superbot-docs-reconciliation)
  connected the records. The old seat setup and archived queue were unnecessary for current product work.
- **Decisions.** Keep anchored sector sections as historical reference. Route the [nine external handoffs](../docs/archive/README.md#fleet-handoffs)
  through the archive. Keep proposals for checker, claim and CI changes in [the CI map](../docs/operations/ci-what-runs-where.md#december-check-before-opening-a-pr).
- **Parallel work.** Main claim search found only its README. Read open PRs separately. No guarantee about unpublished work.
  All 61 telemetry-linked cards dated 26–27 December had terminal badges. This does not certify their outstanding journeys.
- **Fleet Manager handoff.** Keep successor scope parked. Point to product routes, flag historical project stubs
  and distinguish cloud connector limits from laptop capabilities. No estate edits.

## 🛠 Friction → guard

The due checker printed “not due” with latest #None in scratch. The marker checker only establishes
internal consistency. #2404 is open, authored by the owner account in August. Loop health skipped
without gh or a token. Do not infer current credential or external executor health from that author.

## 💡 Session idea

Test the source-to-dashboard status round trip. Five historical badges render as ideas.
[Evidence and proposed fixture](../docs/ideas/README.md#tooling-and-rebuild-captures).

## Remaining reconciliation work

1. On a complete checkout fetch main and compare merge dates again, including lower numbers
   merged late and both documentation batches. Run band status, ledger, stale claims, plan drift,
   sector freshness and loop health with history. Verify outstanding PR conflicts and routine operation.
2. Check the five export discrepancies. Run the drift report and authoritative dashboard export
   after the final card, telemetry and any badge corrections. Verify mirrors and review service
   watch paths before merging changes to generated panel or site files. This selective copy lacks
   the complete generator inputs. No partial export was committed.
3. Recheck strict docs, plan homing, supersession, context, session and full quality results on
   the integrated head. Reset the marker only after substantive work lands, using the then latest
   verified merged number and its floored band. Close #2404 only after the record lands.

## 📤 Run report

- **Did:** documented current routes, findings and planning. **Outcome:** partial reconciliation.
- **Shipped:** #2752 navigation. Check the planning PR for its final merge and verification.
- **⚑ Owner decisions needed:** sharing and paid AI scope, later list work and any enforcement changes.
- **⚑ Owner manual steps:** none for these documentation changes.
- **⚑ Self-initiated:** none.
- **↪ Next:** coordinate matcher fixes and the separate model deadline via [NEXT-TASKS](../docs/NEXT-TASKS.md).
