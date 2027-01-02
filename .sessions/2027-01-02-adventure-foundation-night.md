# 2027-01-02 — Private Adventure workshop and written plans

> **Status:** `complete`
> **📊 Model:** gpt-6

## Context delta

- **Needed but not pointed to:** The partner's reserved actor IDs and provider schema.
- **Pointed to but didn’t need:** Live access and production state. Cloud only.
- **Discovered by hand:** The generic vote renderer expects both odds fields. Alternating seats need neither. An older response can arrive on the same turn after the player asks a new question.
- **Decisions made alone:** Reversible demo numbers and fixed seed in the [workshop guide](../docs/planning/adventure-workshop.md). No permanent balance or schema decision.
- **Flagged for maintainer:** Real model quality, private Discord controls and deployment remain open. The combined checkout includes the partner's active card until that lane closes.
- **🛠 Friction → guard:** Git push had no username. Used the authorized GitHub connector, compared Git trees and published a partner smoke test that fails if the package is missing.
- **⟲ Previous-session review:** #3007 preserved the canonical turn events and instant hero route. Keep those, with bounded presentation for alternating turns.
- **💡 Session idea:** Offer a private “why was this unavailable?” replay explaining the exact action prerequisite that changed, using only observations visible at the time.

## Evidence

Fleet route → main `1ab6d2f413324f78ea7f9ea750f7efa996b7cf19` after #3014. Reviewed #2838 through the #3013 notice, #3007/3008, #3011–13 and current claims. Launcher and held work separate. The foundation and partner start from the same main. Integration worktree inspected #3016 `b6ee2e21c4a5d80ff4483f83abe1ddeb3aa81d8f`. It accepts an actor alias, reserves party and accepts innate phase and telekinesis. Overload is standalone only on that revision. One combined candidate only. Reconcile any subsequent partner commits before release.

Independent workshop, bestiary and bridge work followed by cross-review and adversarial checks. Fixed swapped builds on replay, superseded requests, late or detached generation, rechecking after quota reservation, sensitive moderation inputs, stale permissions, missing resources, misleading history and inconsistent scenario overrides. No real Discord, provider, configuration, migration, production storage, paid tests or release. No permissions or fixtures to restore.

Local Python 3.12.16 with requirements and requirements-dev. Offline scripts use dummy configuration. All counts below are separate and overlap.

- `pytest tests/ -n 4 -q --tb=short` during foundation development, 21,047 passed, 547 skipped, 51 warnings. This began before the last additions.
- `pytest tests -k adventure -q --tb=short` first found a renderer KeyError after removing only one vote odds field. Corrected both. Repeat 647 passed, 106 skipped, 20,873 deselected before the partner join.
- `python tools/game_sim/adventure_sim.py 5` and `python tools/game_sim/adventure_sim.py 2 --menus` with PYTHON_DOTENV_DISABLED=1 and DISCORD_BOT_TOKEN_PRODUCTION=offline. Both completed. First attempt without the dummy value stopped at config import.
- `python tools/game_sim/workshop.py --demo`, with --no-chain, --no-chain --dry, --unavailable and --story separately, plus interactive history and written valve rehearsals. Three actions with the wheel, two blocked escapes without a chain, immediate exit without steam. Independent 160 replay probes passed.
- `ruff check . --exclude .github,tests,venv,env,build,dist,bootstrap.py` and matching `ruff format --check`. `mypy disbot/` passed (1,202 foundation files, 1,214 combined). Strict architecture, consistency, deferred recovery and docs checks passed. Architecture reported 35 existing warnings. Isolated typing without normal import roots produced unrelated diagnostics. CI on d3766c94e caught an orphan and badge. Both fixed, Code Quality and CodeQL green on ee1b43b40.
- Combined `pytest tests/unit/services/test_adventure_{imagination,proposal,encounter,workshop,bestiary,concept}.py -q --tb=short` in Bash, 261 passed. `python tools/game_sim/adventure_partner.py` passed using the actual adapter with a fake generator. All five kinds exercised. The story reached quiet. No provider acceptance inferred. See PRs for final commit IDs and CI.

## 📤 Run report

- **Did:** Rehearsed a confirmed ghost and farmer escaping a Ticket Engine · **Outcome:** partial
- **Shipped:** Draft #3015 and isolated combination with #3016. No release.
- **Run type:** manual
- **⚑ Owner decisions needed:** Questions 5–7 in the guide remain open. No answer assumed.
- **⚑ Owner manual steps:** Only supervised acceptance and any later release approval.
- **⚑ Self-initiated:** none
- **↪ Next:** Check final partner head, run the five-minute rehearsal, then decide on supervised integration. Discard local preview state to roll back. Never ship the two component histories again after a combined release.

## Supervised merge follow-up · 2 January

The owner requested merging the Adventure work after the overnight hold.
Combined #3017 incorporates #3015 at 2e483363a and the finished #3016 at
90ea6bb30, preserving both session rows and removing both completed claims.
The later partner head requires an explicit actor side. The initial combined
smoke and one gateway test failed. The player projection now identifies the
party side and rejects enemy impersonation. The bridge applies the channel's
tone once. Innate overload now passes through the combined review fixture.
The earlier statement about standalone overload applies only to b6ee2e21c.

Independent review reproduced the actor mismatch and identified the tone issue.
The combined focused command above now passes 302 tests. Both offline runners
passed, including the generated story ending quiet. No provider calls, live
configuration changes or SQL. Merge the combined history once, with the
workshop still offline. See #3017 for the exact release and CI state.
