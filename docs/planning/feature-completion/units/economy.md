# Economy — completion certificate

> **Status:** `living-ledger` — per-unit completion certificate; updated as the unit is assessed /
> certified. Source + merged PRs win. System: [`../README.md`](../README.md).

> **Unit:** `economy` · **Type:** server-fn · **Family:** economy
> **State:** ◐ assessed · **Assessed:** 2026-06-28 · **Certified:** —
> Source: `disbot/cogs/economy_cog.py` (commands + `!economymenu`/`/economy` + Help hook) ·
> `disbot/views/economy/` (`main_panel.py` `EconomyPanelView` · `work_panel.py` · `shop_panel.py`) ·
> `disbot/services/economy_service.py` (the single audited money seam) ·
> `disbot/services/economy_helpers.py` (jobs/shop/daily tables) ·
> `disbot/services/shop_purchase_workflow.py` · `disbot/utils/db/economy.py` ·
> `disbot/cogs/economy/schemas.py` (Phase-1 bindings) · `disbot/utils/settings_keys/economy.py`

> Assessed during the completion-first arc (Q-0209). Core economy (daily · work · shop · balance) is
> **money-safe and fully audited**: every coin mutation goes through `economy_service`
> (credit/debit/transfer/bet_and_settle/refund), pinned by the INV-F AST invariant, with atomic
> transfers and `economy_audit_log` rows + `EVT_BALANCE_CHANGED` on every change. It has a persistent
> panel with no dead-ends and Help integration. The honest gaps are **best-in-class breadth** — no
> public user-to-user `give`/`pay` command (the `transfer()` primitive exists but is unexposed), no
> leaderboard of its own (delegated to the Leaderboard unit), no bank/wallet split, **no admin
> balance panel** (set/add/reset), and a **hardcoded, non-configurable currency** — plus the daily/work/
> shop tables being static-in-code. Scope decisions, not defects.

## 30 December · Held candidate [#2882](https://github.com/menno420/superbot/pull/2882)

[Cloud evidence](../../../../.sessions/2026-12-30-qa30-recovery.md) for #2875. Live assessment remains open.

Automatic log adoption now yields to a concurrently saved choice or clear. Check both staff and ordinary accounts during log reassignment, channel recreation and permission loss. Validate a reversed wager, refund and a contribution overlapping a disbursement without repeating actual payouts.

## 29 December · Held [#2879](https://github.com/menno420/superbot/pull/2879) in review for #2875

Source, automated fixtures and independent peer review on the [combined code](https://github.com/menno420/superbot/commit/20d343de8af288a56e94d1106129b69275113e69). See [handoff](../../../../.sessions/2026-12-29-qa29-deep.md) for evidence boundaries. No new live verdict.

Public destinations could receive transaction logs through both legacy and current settings. The corrected delivery checks private staff access on every send, including moderator role arbitration. Startup skips ambiguous public, cleared or missing bindings. An unconfigured guild can still adopt one private economy-log. A failed log does not undo earnings. Binding history records the actor, the current ID alone does not prove who chose it.

- [ ] Inspect the actual audience before spending. Try private Work and a purchase with an ordinary observer. Revoke channel privacy and check for no log, then restore and verify exactly one delivery. Confirm setup guidance and try a deleted namesake channel in disposable QA. Do not copy receipts into issue comments.

## 29 December 2026 · Branch evidence and pending live checks

The supervised d71d52fc session reported 0 → 1,047 Daily → 1,122 after Cashier (+75 coins, +15 XP). Immediate retries refused. Streak 1, level 4, 17/380 XP. Public Help → Earn and spend coins → Balance exposed the wallet to a second account. Overview was restored.

Cloud fixture on 74e96d3d: Treasury renders the caller’s wallet and replaces the shared Economy post. Restored Inventory buttons also replace it. Branch `codex/qa29-private-treasury` sends both privately on shared posts. Check both accounts, Refresh and Back after deployment. Confirm private sources stay in place and explicit prefix commands keep their audience. No live pass.

[Candidate #2875](https://github.com/menno420/superbot/pull/2875) tests private Balance, failed sends, refusals and mastery pay. Recheck public Help and private slash entry with two clients. Confirm cooldown, lost item and pay preview against receipts without resetting progress. Keep intentional public prefix results separate.

Assessment remains open. See the [supervised handoff](../../../../.sessions/2026-12-29-qa29-cloud.md) and [live checklist](https://github.com/menno420/superbot/issues/2838).

## Rubric (server function)

### A. Functional completeness — "does its job, in every case"
- [x] **Core promise delivered** — `!daily` (6 streak-weighted rarity tiers), `!work`/`!joblist`
      (per-job pay + mastery bonus), `!shop`/buy (unique items via the purchase workflow), `!balance`
      (`bal`/`wallet`) — all on `EconomyPanelView` (`economy_cog.py`, `views/economy/`).
- [ ] **Every best-in-class sub-option exists** — ❌ **partial.** **Missing vs UnbelievaBoat/MEE6:**
      public user-to-user `give`/`pay` command (primitive exists, no command) · bank vs wallet split ·
      robbery/crime risk mechanic · income/multiplier roles · roles-for-currency shop · seasonal/event
      economy. → punch-list #2.
- [x] **Failure modes honest** — `InsufficientFundsError` raised (not swallowed); transfer rejects
      self-pay and ≤0 amounts; cooldowns enforced both command-side and view-side
      (`economy_service.py`).
- [x] **Idempotent / atomic** — daily uses a conditional `claim_daily_if_ready()` UPDATE (no
      double-claim race); transfers wrap two UPSERTs + the audit insert in one `conn.transaction()`;
      shop purchase is a workflow-owned transaction (Q-0071).

### B. Reachability & UI — "the most convenient way"
- [x] **A command panel exists** — `EconomyPanelView` (persistent, registered via `@register`): Daily ·
      Work · Shop · Balance · Inventory · Jobs · Treasury · Overview buttons across rows; restored on
      restart (`views/economy/main_panel.py`).
- [x] **Reachable every natural way** — `!economymenu` (persistent) + `/economy` (ephemeral) + the
      individual commands + Help hook; Inventory + Treasury are hub children (`subsystem_registry.py`).
- [ ] **Integrated into the Setup wizard** — ⚠️ **N/A by design (Phase 1).** Economy declares only
      bindings (the economy-log channel auto-provisions); no participation schema yet (deferred to
      Phase 2c, `cogs/economy/schemas.py`). Acceptable waiver — there is little an operator must
      configure at onboarding. → note, not a blocker.
- [x] **Return navigation** — the prior disabled-dropdown dead-end was fixed (`_WorkResultView` Back
      button); every ephemeral sub-view carries a `_back_target` chain back to Economy.
- [x] **In-place, not spammy** — the persistent panel edits in place; sub-views replace + Back
      re-renders.

### C. Convenience
- [ ] **Admin balance ops** — ❌ **missing.** No `!set`/`!add`/`!reset balance` operator commands and
      no admin economy panel; only `!setlogchannel` (administrator, audited binding). → punch-list #3.
- [x] **Sensible defaults** — daily 6 tiers (Common 500–999 … Mythic 5000); work base 50–1200 + 1%/
      completion mastery (cap 100%); 3 shop items; daily 24h / work 1h cooldowns
      (`economy_helpers.py`).
- [x] **Clear feedback** — daily shows tier + emoji + coins + new balance + streak + odds; work shows
      job + earned + XP + new balance + mastery; shop confirms item + price + new balance; insufficient
      funds shows the balance.

### D. Authority & safety
- [x] **Authority re-checked** — user surfaces are self-gating (your own wallet); cooldown re-checked
      **after** deferral (race-safe); shop affordability re-checked inside the purchase workflow;
      `!setlogchannel` is `administrator`-gated.
- [x] **All money mutations through the audited seam** — `economy_service` is the single writer;
      INV-F (`tests/unit/invariants/test_inv_f_economy_service.py`, AST) forbids direct
      `db.add_coins`/`db.set_coins` outside the service; every call writes `economy_audit_log` + emits
      `EVT_BALANCE_CHANGED`.
- [x] **Resource creation safe** — the economy-log channel auto-provisions on ready/join; the channel
      pointer is set via `BindingMutationPipeline` (audited).
- [x] **Reuses governance** — capabilities declared (`economy.currency.*`, `economy.shop.*`,
      `economy.settings.configure`); no second allowlist.

### E. Configuration
- [x] **Binding routes through the pipeline** — the log channel via `BindingMutationPipeline` (audited);
      no raw-key writes.
- [ ] **Tunable settings** — ⚠️ **none in Phase 1.** Currency name/emoji is **hardcoded** (`🪙`
      "coins", not guild-configurable); daily tiers, work pay, and shop prices are **static in code**
      (`economy_helpers.py`), not operator-tunable. → punch-list #4 (currency-name) / #2 (richer config).
- [x] **`settings_keys`** — no live KV scalars; the legacy `ECONOMY_LOG_CHANNEL` key is superseded by
      the binding lane.

### F. Wiring & discoverability
- [x] **Registry** — key `economy`, `category: economy`, `visibility_tier: user`,
      `entry_points: [economymenu, daily, work, balance]`, related `[inventory, mining]`,
      `ui_priority: 10`, 5 capabilities (`subsystem_registry.py`).
- [x] **Discoverable in Help** — `build_help_menu_view` hook + `/economy`.
- [x] **Homed in `ownership.md`** — `services/economy_service.py` owns every coin-balance mutation
      (INV-F).

### G. Tests & evidence (required for ✔)
- [x] **Behavior tests** — `test_economy_service.py` (credit/debit/transfer/bet_and_settle audit +
      emit; insufficient-funds; ≤0 rejection); `test_economy_db_txn.py` (conditional debit, upsert,
      audit insert, flow aggregations); view-lifecycle + work-result + treasury/inventory button tests.
- [x] **Authority/atomicity tests** — `test_economy_service_concurrent.py` (20 concurrent ops emit
      per-call, no silent collapse); transfer transaction isolation.
- [x] **Mutation-seam tests** — INV-F AST fence.
- [ ] **Live walkthrough recorded** — pending. → punch-list #5.
- [ ] **Owner ✔** — pending. → punch-list #6.

## Punch-list (clear these to certify)

1. **Public `give`/`pay` command** *(deepening, turn-key)* — expose the existing audited
   `economy_service.transfer()` as a user command (self-pay + amount validation already enforced at the
   seam). The lowest-effort, highest-value completeness gap.
2. **Best-in-class breadth (rubric A)** *(owner-paced, deepening)* — bank/wallet split · robbery/crime ·
   income/multiplier roles · roles-for-currency shop · richer operator-tunable daily/work/shop config ·
   seasonal events.
3. **Admin balance panel (rubric C)** *(deepening)* — `!set`/`!add`/`!reset balance` operator commands
   (or panel buttons), each through `economy_service` (audited) — today there is no operator money tool
   beyond the primitives.
4. **Configurable currency name/emoji** *(deepening)* — a guild-level currency-name override instead of
   the hardcoded `🪙`/"coins".
5. **Live walkthrough** *(owner / live-bot)* — `/verify-bot` boot + scripted click-through (panel →
   daily → work → shop buy → balance), with screenshots.
6. **Owner sign-off** — maintainer uses it and confirms "it does its job the most convenient way."

## Evidence
- **Tests:** `tests/unit/services/test_economy_service.py` · `…/test_economy_service_concurrent.py` ·
  `tests/unit/db/test_economy_db_txn.py` · `tests/unit/invariants/test_inv_f_economy_service.py` ·
  `tests/unit/views/test_economy_*.py`
- **Walkthrough:** pending (punch-list #5)
- **Owner sign-off:** pending (punch-list #6)

## Verdict
Economy's **core loop is money-safe and fully audited** — one mutation seam (INV-F-pinned), atomic
transfers, audit + event on every change, a persistent dead-end-free panel, and strong concurrency
tests. It is **not yet `✔ certified`**: the headline gaps are a missing **public `give`/`pay`** (#1,
turn-key), **best-in-class breadth** (#2), an **admin balance panel** (#3), and **hardcoded currency** /
no operator-tunable config (#4) — plus the owner walkthrough/sign-off (#5/#6). No safety/audit/dead-end
issues found.

## 29 December · [Cloud audit #2878](https://github.com/menno420/superbot/pull/2878)

9ecbfba4 and a50ace3b. Two simulated members opening Jobs or Work replaced a shared hub with personalized information. Shared Overview could also display a streak and cooldowns. Shared panels now show generic guidance and send personal results privately. Daily logs omit streaks. Typed commands retain their existing audience. Successful transactions can still be logged separately, including amounts and purchases. Check the visibility of the configured or automatically adopted economy-log channel before testing.

Use two clients for public Help, restored hub and private slash paths. Check Overview, Jobs, Work, Daily, Shop purchase, expiry and Back. Confirm a refusal never posts publicly and repeated clicks produce one payment. Compare pay, mastery, wallet and XP without resetting progress.

Source and fixture evidence only. See the [session](../../../../.sessions/2026-12-29-qa29-cloud-audit.md) for review and the held candidate for exact CI. Live verification and owner assessment remain open.

## 30 December · Cloud regression checks

[Candidate evidence](../../../../.sessions/2026-12-30-qa30-probes.md) · No live acceptance or status change. Blackjack and RPS callbacks carry a per-match ID in existing escrow rows. Verify reversed rematches, ties and sufficient balances. Test locked entry versus recovery only on disposable data.

## 30 December · QA33 supervised results

#2925 added eight previously skipped concurrent-action cases to the
disposable PostgreSQL recovery job. All eight passed. The supervised
free match left the challenger's coins unchanged. Neither check proves
exactly-once delivery across ambiguous commits or failed notifications.
Some guilds still lack economy logs. No channel settings were changed.

## 31 December · QA35 supervised results

[Discord check on worker d5f16a87](https://github.com/menno420/superbot/issues/2838#issuecomment-8257483930)

One Daily claim and one free Work shift through private Economy each produced
a receipt. The wallet changes matched each receipt and their total. Streak and
mastery advanced once each. Both cooldowns and Back worked. A second client
saw neither receipts nor wallet. Neither action was retried. Staff log delivery
and recovery from a lost receipt remain unverified in live use.
