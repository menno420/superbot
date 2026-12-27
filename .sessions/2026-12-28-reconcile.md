# 2026-12-28 — SuperBot documentation catch-up

> **Status:** `complete` — one catch-up pass through the merge of #2756.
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
internal consistency. #2404 was open at intake, authored by the owner account in August. Loop health skipped
without gh or a token. Do not infer current credential or external executor health from that author.

## 💡 Session idea

Test the source-to-dashboard status round trip. Five historical badges rendered as ideas before correction.
[Evidence and proposed fixture](../docs/ideas/README.md#tooling-and-rebuild-captures).

## Follow-up verification after #2754

- #2752 and #2754 merged. [Full CI](https://github.com/menno420/superbot/actions/runs/52187126904)
  at `a41d0c59` had 18,836 passes, 240 skips, two expected failures, 49 warnings and
  72 passing PostgreSQL checks. CodeQL passed. The #2754 merge tree matches the tested head.
- The connector supplied the revision trees and 1,300 commit records through the prior marker.
  First-parent subject matching alone misses #2681 and #2742. Verified both merge SHAs in history
  and their base and merged dates on GitHub. Ran the band classifier with connector data,
  compared the ledger range parser's exact 320-number set with the merge list and confirmed
  zero missing or extra numbers. The 40-issue fallback gave an August author pass and no
  scheduled-executor evidence. There is no claim of a working external executor today.
- Verified all 919 Markdown blobs under docs and 1,162 Python blobs under disbot against
  GitHub before final edits. The docs checker excludes the transient claim from its census.
  Strict docs, plan homing, sector map, sector freshness, context validator and strict supersession
  passed. The plan drift scan flagged 22 possible overlaps. Nine strong matches still have distinct
  open scope: filter reply packs, named lists, original wishes and their delivery plan, parked
  Project Moon parity, remaining pointer families, returning setup, outstanding QA and web stages.
  Keep them indexed by disposition. A code reference alone cannot establish completion.
- The complete generator inputs were available after the second merge. Verified the recent card
  window against the GitHub tree (75 newest files for a 60-item feed), all 258 ideas and the
  signed merge commit for build metadata. Ran the authoritative exporter and drift check.
  Corrected five historical badges and four missing bug summaries. The first dry comparison
  associated “counting” in a swear jar title with the separate Counting game. Naming the actual
  affected subsystems removed that false signal. Public changes are limited to generated metadata,
  status and idea links. No bot JSON or command behavior changes. Panel and site paths can trigger builds.
- Claude's [#2753](https://github.com/menno420/superbot/pull/2753) opened during review.
  Its plan reports a live expiry, protected links and code, blocked words and cleanup checks.
  The speechlock rename and image errors belong to that branch. At `dad6b106` GitHub reported
  a conflict after #2754. Keep both `2026-12-28-reconcile` and
  `2026-12-28-speechlock-and-picture-errors` exactly once, then regenerate on that branch
  with [the existing recipe](../docs/operations/generated-data-merge-recipe.md). At `f85c1a12`
  both rows were present once. Regenerate on any further collision. No edit to Claude’s branch.

## Closeout review

- [#2756 checks](https://github.com/menno420/superbot/actions/runs/52188190212) recorded
  18,836 passes, 240 skipped, two expected failures and 49 warnings. PostgreSQL, CodeQL,
  dashboard and site CI passed. Merge `02998c1c` sets the reviewed boundary. The next
  trigger is at PR 2760. The scoped ledger plus current state matches 323 merges.
  The entire archive also matches issue #2394 and a prediction of boundary #2400.
  Keep both historical mentions out of delivery counts. Recheck the trigger after the marker lands.
- GitHub reported #2753 at `f85c1a12` unmergeable after #2756. Both PRs touched
  the four site and panel outputs. Refresh the branch against main and regenerate
  from combined sources. Check the actual conflict list first.

- Scanned all 1,204 main cards through #2754 using the session gate parser.
  All 350 from 9 July onward have a terminal token. Of the 854 earlier cards,
  726 say complete, 102 lack a recognized token, 25 are audit or reference
  and one says completed. Preserve their original wording. None of those
  counts establishes an active assignment.
- All 343 telemetry IDs are unique. Eight 9 July cards lack an exact ID.
  The row `2026-07-11-codex-prompt-refresh` has no matching card. The
  similarly named fleet overview already has its own row. Preserve this
  discrepancy rather than guessing attribution.
- The wording of #2754 inadvertently used GitHub's automatic closing syntax
  for #2404 in a negative sentence. Corrected the description, reopened
  the issue and verified it. The [trigger](https://github.com/menno420/superbot/actions/runs/52187906185)
  had created #2755 during that interval. Both concern one pass.
- The generated update retains all 552 commands. Only status on 12 rows and
  idea links on 114 rows changed in the public command records. The seven
  Cleanup rows and five Swearjar rows reflect their open bugs. The private
  dashboard feed includes the 43 bug records and 258 idea records. Site and
  panel deployment and user acceptance were not inspected in this cloud review.
- Use the existing [task routes](../docs/AGENT_ORIENTATION.md#quick-routes)
  and [all 16 subsystem guides](../docs/subsystems/README.md#subsystem-index).
  Keep archived sector lists out of current planning. Confirm any external
  routine or control-panel access in its own environment.

## 📤 Run report

- **Did:** documented current routes, findings and planning. **Outcome:** follow-up verification recorded above.
- **Shipped:** #2752 navigation, #2754 planning and #2756 feeds. The current-state marker records closure after integration.
- **⚑ Owner decisions needed:** sharing and paid AI scope, later list work and any enforcement changes.
- **⚑ Owner manual steps:** none for these documentation changes.
- **⚑ Self-initiated:** none.
- **↪ Next:** coordinate matcher fixes and the separate model deadline via [NEXT-TASKS](../docs/NEXT-TASKS.md).
