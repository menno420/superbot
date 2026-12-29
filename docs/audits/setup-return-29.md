# Installation and returning owners · 29 December 2026

> **Status:** `audit` · [Session 07 draft #2814](https://github.com/menno420/superbot/pull/2814) against main 1057a8a. Offline evidence only. Hold both worker and site changes for coordination.

## Decision for the morning

Ready for supervised QA. Do not recommend unattended installation yet. The [held Welcome draft #2729](https://github.com/menno420/superbot/pull/2729) records that the bot profile offered only Administrator, already selected, on 27 December. The operator closed before submission. The public Add to Discord link in `botsite/site_data.py` supplies only a client ID. Current scopes, grants and whether the two routes agree need a supervised check. The proposed v2 instructions explain how to decline Administrator. They cannot change Discord's defaults.

**Owner decisions** · Approve a minimal installation profile and a supervised QA window with two distinct member histories and a second administrator. Recommend starting with View Channel, Send Messages and Embed Links where used. Have the authorized application owner verify the bot and application command scopes and change any Administrator default. Approve releases separately after review, including the independent #2729 hold. Do not deploy from this checklist.

## Paths and evidence

| Server | Supported path and limits |
|---|---|
| A · fresh | `SetupCog._handle_join` applies Q-0278 starter flags in the absence of a session. No automatic workspace. The launcher tries system, staff-like, bot-like and other writable channels, text when embeds are unavailable, then an owner DM. Closed DMs can leave no prompt. Open `/setup` in the server. |
| B · established | Select features, **Use existing only**, pick by identity and inspect effective access. Do not infer privacy from a name. Essential reopens saved log, staff, transcript, Welcome and command choices. A missing target needs review. |
| C · legacy | Stored false beats a default. One chosen XP rate component protects the group in the starter step. A missing session with older settings still looks new for absent starter keys. Existing destinations can make newly enabled logging or farewells visible. Check before reinstalling. |
| D · restricted | **Review permissions** then **Recheck access** per destination. No Manage Channels needed to reference an existing staff log. No Manage Roles needed just to reference staff. New channels, automated grants and cleanup have independent checks. |
| E · games/social | **Use as is**, then `/help` and try an allowed game. Setup completion is optional. Command limits, member rights and game-specific needs still apply. |
| F · management | Choose moderation only. Verify rule exceptions, private logs, bot hierarchy and each enforcement permission separately. Preview recommendations individually. A matching public log name must never cause automatic reuse. |
| G · two admins | Ordinary admins can inspect. Use explicit setup delegation for saves. Advanced review now checks shown draft versions plus current comparisons on Apply and Retry. A writer racing after the check or outside the worker can still win. |
| H · invited back | Existing session retains status and anchor. A stale inaccessible anchor may suppress a new launcher. Try `/setup` directly. Stored progress and retained records are required for resume. No recovery of erased records is promised. |

**Save boundaries.** Use as is and Cancel on access review leave settings alone. The highlighted All steps path is longer than selecting features. Skip is available. Essential Save takes effect per step. Back does not undo a save. Advanced Check changes compares staged work. One by one can exclude a change. Closing keeps the draft. Settings can be changed back, while a newly created resource requires separate cleanup. Automation templates can create a disabled rule separately. Do not assume every tool shares a transaction.

**Permission recovery.** Restore View Channel and Send Messages only at the destination, plus Embed Links for greetings and Attach Files for cards. Check thread rights separately. History matters for message recovery, workspaces and reactions. Keep automatic tickets off without creation rights. Automatic grants need Manage Roles and an ordinary role below the bot. Require explicit staff-only access to private logs and transcripts. Use a different channel or skip instead of expanding server-wide grants. A successful save cannot establish delivery after revocation.

**Review scope.** BUG-0037–0039 already had exact draft retirement, failed-only retry and private log reuse tests. [BUG-0046–0049](../health/bug-book.md#bug-0046--clear-the-list-runs-setup-writers--proposed-in-2814) cover the new synthetic failures. Comparison uses the existing preflight adapters. Disabled comparison and operations without a reader cannot establish freshness. The guard covers the start of the batch, not a transaction across Discord and storage. Check current state after interruptions before retry. In particular, recommendation replacement and unrelated settings writes are not serialized by the Apply lock.

**Welcome.** On main, the pending destination can look saved. #2729 shares the choice between preview and save and explains blocked delivery. Revalidate it against current main and this draft before release. `WelcomeChoice.save` checks policy, actor, destination and role between writes and enables the master last. A partial write may persist. Compare channel, role, DM, farewell and age settings before activation. A successful post emits the greeted event. Missing channels and refused sends cannot establish delivery. Replay suppression in #2814 covers channel and DM independently for a known join timestamp, in one worker, for 60 seconds after success. No durable guarantee, automatic retries or suppression of role handling. A real rejoin has a new timestamp. Optional character access is separate from Welcome and off until confirmed.

## Supervised fresh-server procedure

Follow the [reservation, evidence and cleanup protocol](../planning/feature-completion/acceptance.md). Reserve a disposable guild and distinct actors. Record exact worker, site, panel and enabled flags. Give only the goal first. Record hints separately.

1. Ask the owner to get ready to welcome friends with minimum access. Start at the site, inspect both install routes, record actual scopes and grants, decline Administrator. Stop if it is required. Install once only with authorization.
2. Record the generic greeting and private review. Try as an ordinary member and an undelegated admin. Confirm no privileged detail leaks. Before setup, try Help and one free game. Check that no channel or role appeared.
3. Deny Send Messages in one channel, compare another, restore and rescan. Repeat with embeds and history. Keep management rights off. Try Use as is, Back, Skip and reopening. Select existing resources only.
4. Establish Welcome A. On an authorized build containing #2729 pick B, inspect pending versus saved, cancel and confirm A. Remove access to B and test refusal. Restore, confirm once, compare effective settings and verify the actual post in B.
5. Use a genuinely new consenting account with no prior character. Check account age rules, one greeting, optional DM, entry role and only intended channels. Separately preview character entry with `!startsetup`, verify the affected audience, confirm only agreed changes, then choose privately. Check access before and after. Test lost hierarchy and recovery. Undo through the same setup, disable Welcome separately and verify restored visibility.

## Supervised returning-server procedure

1. Use a separate populated QA guild. Record disabled features, moderation exclusions, channel exceptions, custom role IDs, renamed and deleted targets, log privacy, transcripts, Welcome A, setup status and character history. Use synthetic fixtures for historical rows. Never erase real progress.
2. With permission remove and reinvite the bot. Compare the inventory before touching setup. Test the direct command when the old invitation is inaccessible. Resume an unfinished step, skip it, reopen a completed journey and verify the limits and existing destinations. Require review of missing targets.
3. Prepare one reversible change. Open two reviews. Have a second permitted admin change a live value or explicitly save off. The old review must write nothing and refresh. Revoke delegation on an open panel and expect refusal. Reopen, apply one approved change and compare settings, effective behavior and history. Repeat and check resource counts. Simulate partial failure offline only.
4. On a real established account leave and return with the same character. Verify the expected greeting per join, restored role where eligible and no forced character reset. Revoke destination access and verify no fallback into a public channel. Restore access and verify on a later authorized join.
5. Restore grants, settings, delegations and temporary resources. Compare the original inventory, record residual state privately and release reservations. A failed cleanup stays assigned.

**Session 04** · Keep absent, inherited, invalid and explicit off distinct. Audit sessionless legacy guilds with existing destinations before extending starter flags. **Session 08** · Compare effective Discord install grants, guild overrides, caller access and bot hierarchy. Verify a dashboard admin cannot substitute for explicit setup delegation.

**Evidence** · Python 3.10 focused suite 1,668 passed, six skips. Five database skips exercised in a separate disposable PostgreSQL 16 run of 32 passing cases. No bundled preset exceeded ten operations. The isolated #2729 head cafa39a passed 135 Essential and Welcome tests. Strict architecture had zero errors and 35 existing warnings. Mypy passed 1,170 files. No Discord, browser, production records, provider calls or service changes.
