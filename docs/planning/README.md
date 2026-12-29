# docs/planning — the plan index

> **Status:** `living-ledger` — which plans can still be built. **Last updated:** 2026-12-28.
> The order of work is only in [`NEXT-TASKS.md`](../NEXT-TASKS.md). Source code and merged PRs win.

Read a row for scope and its linked plan for design. The [current state](../current-state.md) records
what is running. This review uses main `63179d87`. “Built” means present in source. Live observations
and owner decisions need their own evidence. Old session prompts describe their original assignment.

## Find the right design

- For an owner request, start with community direction. For a setting, trace the same change through
  Discord, the control API, the dashboard and History. Preserve an older server's choices.
- For a new game mode, look first at the [quiz](../subsystems/quiz.md) and [adventure](../subsystems/adventure.md)
  guides. For a real join, distinguish Welcome delivery from [role-based entry](../subsystems/new-member-start.md).
- For a June or July proposal, check the [archive](../archive/planning/README.md) and later decisions.
  The [24 December stock-take](../audits/stock-take-2026-12-24.md) is a dated baseline.

## Direction awaiting review

| Plan | State |
|---|---|
| [Community direction and review handoff](community-direction-2026-12-27.md) | Owner goals and open decisions. Apply fresh and returning server cases to existing flows. Cross-server identity and unattended automation still need consent and recovery designs. |

<a id="can-be-worked-on-now"></a>

## Active designs and acceptance work

A row can include both shipped work and proposals. Check owner decisions and active claims before starting.

| Plan | State |
|---|---|
| [AI routing, model retirement and spending reserve](ai-routing-and-budget-2026-12-27.md) | Combined draft #2740 includes #2733–35. Follow the [operator handoff](../operations/ai-operator-handoff.md) for the migration collision, retirement, evaluation, cost and sharing gates. |
| [quiz-maker-plan-2026-12-29](quiz-maker-plan-2026-12-29.md) | Members draft quizzes, staff approve, chosen channels play them. Step 1 built (hand writing). No code from members or AI is ever run. |
| [adventure-engine-plan-2026-12-24](adventure-engine-plan-2026-12-24.md) | Story rules, narration, interpreting choices and invention exist. Keep direction (2c) separate. Prove party recovery before expanding. |
| [characters-and-skills-plan-2026-12-24](characters-and-skills-plan-2026-12-24.md) | Skill trees and mixed teams exist. Staffs, bows and robes remain. Rerun balance simulations before adding equipment. |
| [cards-and-ai-controls-plan-2026-12-24](cards-and-ai-controls-plan-2026-12-24.md) | Cards, backgrounds and limited AI proposals exist. Verify permission loss at confirmation. Use Awareness for broader guidance. |
| [superbot-server-plan-2026-12-25](superbot-server-plan-2026-12-25.md) | Character and role entry exists, opt-in per server. Verify a returning member and interrupted setup before quests. Public opening needs moderation, abuse and spending safeguards. |
| [owner-wishes-2026-12-25](owner-wishes-2026-12-25.md) | Original requests and observations. Preserve stored choices. Use the wishes plan for cuts and the website plan for the newer order. |
| [wishes-plan-2026-12-25](wishes-plan-2026-12-25.md) | Discord posts and the scheduler exist. Prove delivery and recovery before extending the [post design](wishes-designs-2026-12-25/posts-on-a-schedule.md) to the panel. Keep renewing cards on the same clock. |
| [setup-wizard-restructure-plan-2026-06-24](setup-wizard-restructure-plan-2026-06-24.md) | Essential Setup is the entry. Reassess Advanced against Check changes and #2723. Verify old settings, failed writes and revoked access. Welcome draft #2729 needs separate review. |
| [visual-experience-plan-2026-12-26](visual-experience-plan-2026-12-26.md) | Reuse comparison, signs, progress and chart helpers. Review portrait reports and refusals under the level 5 trial. Keep remaining copy edits separate. |
| [SuperBot Awareness](superbot-awareness-2026-12-26.md) | Exact-action guidance, the [fishing pilot](fishing-destinations-2026-12-26.md) and consent checks landed. Compare prefix, slash and stale panels before extending destinations. See [AI controls](cards-and-ai-controls-plan-2026-12-24.md#3-what-the-ai-knows-about-the-bot). |
| [website-stages-ai-help-plan-2026-12-26](website-stages-ai-help-plan-2026-12-26.md) | History and repair merged (#2744, #2747); website role menus merged (#2775/#2778/#2789/#2790, Q-0291) — live acceptance journey remains. Test old rows, loss of access and conflicting edits. Q-0289 orders role/channel management, posts and copying after History. |
| [message-rules-words-and-styles-2026-12-27](message-rules-words-and-styles-2026-12-27.md) | Investigation, approved steps 1–2 (#2749–51) and named word lists (#2771/#2772/#2774) merged. Coordinate step 3 with Claude. Presets, AI drafts and translation remain proposals with separate review needs. |
| [filters-per-channel-and-reply-packs-2026-12-27](filters-per-channel-and-reply-packs-2026-12-27.md) | Channel overrides, member responses and forwarded-message/picture checks landed (#2776/#2777, BUG-0045). See the live vs test-only cases. Keep reply packs behind History and separate removal from reactions. Their place relative to roles is undecided. |
| [test-round-plan-2026-12-24](test-round-plan-2026-12-24.md) | Dated cases. Pair with the [later review](../../.sessions/2026-12-27-session-review.md) and [member checks](../operations/member-experience.md). Retest missing evidence or changed paths. |

<a id="parked-not-finished-and-nobody-is-waiting-for-it"></a>

## Parked designs and reusable parts

| Plan | State |
|---|---|
| [ai-btd6-answerability-roadmap-2026-06-09](ai-btd6-answerability-roadmap-2026-06-09.md) | Keep grounding and exposure checks. Verify remaining settings work against current AI policy and real unanswered questions. |
| [ai-roadmap-2026-06-07](ai-roadmap-2026-06-07.md) | June design reference. Use Awareness for exact actions and the operator guide for provider choices. |
| [bot-migration-assistant-plan-2026-06-24](bot-migration-assistant-plan-2026-06-24.md) | Detection and mapping only if a real migration needs them. Preserve explicit confirmation before retiring anything. |
| [explore-hub-federated-world-plan-2026-06-19](explore-hub-federated-world-plan-2026-06-19.md) | Reuse the world registry and flat hub. Map and survival layers stay deferred (Q-0182). |
| [feedback-board-generalization-plan-2026-06-19](feedback-board-generalization-plan-2026-06-19.md) | Reuse the review inbox if submissions warrant tagging. Decide moderation and visibility before public intake. |
| [memory-retention-and-context-economy-plan-2026-07-02](memory-retention-and-context-economy-plan-2026-07-02.md) | Retention simulation belongs with orientation costs. Historical deletion proposals do not authorize pruning records. |
| [myprofile-foundation-plan-2026-06-10](myprofile-foundation-plan-2026-06-10.md) | Profile hub exists. Recheck the welcome hint beside the new member start. Keep it in the server, no join DM (Q-0147). |
| [orientation-cost-reduction-plan-2026-06-30](orientation-cost-reduction-plan-2026-06-30.md) | Reuse short task routes. Measure current reading cost before more changes. Old router counts are stale. |
| [pets-companions-plan-2026-06-09](pets-companions-plan-2026-06-09.md) | Defer care and perks until demand and economy simulations justify another sink. Check the existing creature collection first. |
| [poketwo-musicbot-feature-mapping-plan-2026-06-20](poketwo-musicbot-feature-mapping-plan-2026-06-20.md) | Catch, collection and battles already exist in Creatures. Reuse those flows. Quest and shiny variants are separate proposals. Music stays gated. |
| [procedures-to-skills-conversion-plan-2026-06-17](procedures-to-skills-conversion-plan-2026-06-17.md) | Preserve on-demand procedures where they reduce repeated reading. Keep shared rules reachable without Claude. |
| [project-moon-knowledge-domain-plan-2026-06-21](project-moon-knowledge-domain-plan-2026-06-21.md) | Keep the Limbus source and quiz adapter. Other games need provenance and maintenance capacity before expansion. |
| [rpg-survival-difficulty-design-2026-06-10](rpg-survival-difficulty-design-2026-06-10.md) | Keep optional difficulty separate from mandatory upkeep. Compare existing adventure levels first. |
| [settings-pointer-lane-convergence-plan-2026-06-13](settings-pointer-lane-convergence-plan-2026-06-13.md) | Delegated apply shipped. Governance role pointers remain deferred in binding_backfill.py. Q-0119 selected a reserved schema. Require migration and rollback proof. |
| [voice-music-architecture-review-2026-06-20](voice-music-architecture-review-2026-06-20.md) | Decision pack only. Playback stays gated on Q-0041. |
| [web-tier-centralization-proposal-2026-06-19](web-tier-centralization-proposal-2026-06-19.md) | Compare service checks and watch paths before sharing CI. Preserve independent deployments. |

## Reuse before proposing new work

| Request | Existing implementation | Evidence needed for the next change |
|---|---|---|
| Universal quiz | [Topics](../../disbot/services/quiz/topics.py) include BTD6 and Limbus. [Modes](../../disbot/services/quiz/match.py), [server policy](../../disbot/services/quiz/config.py) and [scheduling](../../disbot/services/quiz_plan_service.py) already serve the commands. | Try a group larger than two. If staff-authored packs are wanted, validate questions and isolate servers before accepting submissions. Preserve cancellation of interrupted games and separate claims for planned starts. |
| Setup and AI checkup | [Server check](../../disbot/services/server_check.py) separates saved, working and permitted. [Advisor payload](../../disbot/services/setup_advisor_payload.py) limits disclosure. | Reuse the read model locally. A new AI tool would need its own access and privacy review. Reject stale consent and compare denied channels without exposing names. |
| Gameplay recovery | [Adventure service](../../disbot/services/adventure_service.py) locks and saves turns. [Quiz service](../../disbot/services/quiz_service.py) cancels interrupted matches. | For each game, test the documented restart outcome and a duplicate action. |
| New member rewards | [Adventurer start](../../disbot/services/adventurer_start.py) handles preview, role and undo. [Tests](../../tests/unit/services/test_adventurer_start.py) cover returning members and role failure. | Confirm a real rejoin, retry and undo without changing private access. Any reward needs a once-per-guild-and-member record first. |

## Finished, but still in this folder

The bot or the websites name these files in their source. Editing that source restarts them, so the files stay
until such an edit happens anyway. **Do not act on them.**

- [adaptive-setup-access-routine-platform-2026-06-08](adaptive-setup-access-routine-platform-2026-06-08.md)
- [btd6-conversation-grounding-plan-2026-06-10](btd6-conversation-grounding-plan-2026-06-10.md)
- [consolidation-fleet-plan-2026-06-23](consolidation-fleet-plan-2026-06-23.md)
- [creature-game-design-and-sim-2026-06-20](creature-game-design-and-sim-2026-06-20.md)
- [dashboard-live-editor-plan](dashboard-live-editor-plan.md)
- [dashboard-vision-finalized-state](dashboard-vision-finalized-state.md)
- [developer-dashboard-plan](developer-dashboard-plan.md)
- [fishing-gear-numbers-2026-06-27](fishing-gear-numbers-2026-06-27.md)
- [fishing-minigame-design-2026-06-22](fishing-minigame-design-2026-06-22.md)
- [fishing-open-world-expansion-plan-2026-06-18](fishing-open-world-expansion-plan-2026-06-18.md)
- [mining-economy-balance-2026-06-22](mining-economy-balance-2026-06-22.md)
- [mining-hub-redesign-2026-06-15](mining-hub-redesign-2026-06-15.md)
- [mining-structures-skill-tree-plan-2026-06-14](mining-structures-skill-tree-plan-2026-06-14.md)
- [safety-community-family-plan-2026-06-13](safety-community-family-plan-2026-06-13.md)
- [server-management-implementation-plan-2026-06-05](server-management-implementation-plan-2026-06-05.md)
- [starboard-plan-2026-06-21](starboard-plan-2026-06-21.md)
- [ultracode-fleet-plan-2026-06-19](ultracode-fleet-plan-2026-06-19.md)
- [ux-lab-interface-gallery-plan-2026-06-12](ux-lab-interface-gallery-plan-2026-06-12.md)
- [website-two-site-split-plan-2026-06-19](website-two-site-split-plan-2026-06-19.md)
- [website-v2-verification-2026-07-07](website-v2-verification-2026-07-07.md)

## Not plans

Numbers and reference pages. The Ideas Lab’s operating decisions and rejection ledger still apply.

- [fishing-boathouse-numbers-2026-07-01](fishing-boathouse-numbers-2026-07-01.md)
- [fishing-bonus-catch-numbers-2026-06-27](fishing-bonus-catch-numbers-2026-06-27.md)
- [fishing-charm-craft-numbers-2026-06-27](fishing-charm-craft-numbers-2026-06-27.md)
- [fishing-coral-numbers-2026-07-01](fishing-coral-numbers-2026-07-01.md)
- [fishing-dock-numbers-2026-07-01](fishing-dock-numbers-2026-07-01.md)
- [fishing-fishery-numbers-2026-07-01](fishing-fishery-numbers-2026-07-01.md)
- [fishing-pearl-numbers-2026-06-28](fishing-pearl-numbers-2026-06-28.md)
- [fishing-rod-craft-numbers-2026-06-27](fishing-rod-craft-numbers-2026-06-27.md)
- [fishing-tide-pool-numbers-2026-07-01](fishing-tide-pool-numbers-2026-07-01.md)
- [forge-numbers-2026-06-15](forge-numbers-2026-06-15.md)
- [gear-set-numbers-2026-06-11](gear-set-numbers-2026-06-11.md)
- [home-numbers-2026-06-15](home-numbers-2026-06-15.md)
- [mining-luck-light-numbers-2026-06-27](mining-luck-light-numbers-2026-06-27.md)
- [project-moon-prebuild-recon-2026-06-21](project-moon-prebuild-recon-2026-06-21.md)
- [respec-numbers-2026-06-15](respec-numbers-2026-06-15.md)
- [simulation-driven-design-2026-07-02](simulation-driven-design-2026-07-02.md)
- [superbot-ideas-lab-2026-06-05](superbot-ideas-lab-2026-06-05.md)
- [titles-numbers-2026-06-15](titles-numbers-2026-06-15.md)

- [`feature-completion/`](feature-completion/README.md): one review per feature.
- [`production-readiness/`](production-readiness/README.md): dated risk assessments. Recheck current failure paths before release.

## Rules

- A new plan gets the badge `plan` and a row here. When its work is live, it becomes `historical` and moves with
  fleet-manager's `tools/archive_move.py`, which rewrites every link.
- One fact, one home: this page says one line per plan, the plan says the rest.
