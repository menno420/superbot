# Attack on schedule.md (2026-12-25, code read at 629b44f5)

> **Status:** `plan` — the attack on that design; every change in it was accepted. Read at main `629b44f5`, 2026-12-25. Source code and merged PRs win.

**Verdict.** The two gates (claim, take) hold: no way found to send one planned slot twice through a crash or two bots. But a post can be **silently lost**, or sent **at a time the owner just changed**, around edits, pauses, deploys and one broken rule. Fix 1-8 before building; all are small. Profile cards do not fit this engine: take them out of PR 1 and out of migration 134.

Proof marked **[T n]** = line n printed by a throwaway script (`attack_schedule.py`, not kept): two real connections, own database `attack`, the design's own migration and take statement; the claim was written from the text of §3. The server is PostgreSQL **16.2**, not 18. It has no time zone names, so times below are worked out by hand and §3 "Clock changes" was **not** re-tested by me. Nothing was sent to Discord.

## Must change

**1. HIGH: one broken rule stops the posts of every server.** §3 does not say what happens when one rule raises. Today `tick()` runs `for rule in due: await self._dispatch_one(rule)` with no catch per rule; the catch is around the whole tick (`automation_scheduler.py`, `run_forever`). `next_slot` may raise (unknown zone, a config without `time` or `start_at`), and that happens before the claim commits, so `next_run_at` stays old. It is picked first again every 30 seconds, and nothing after it is ever reached.
→ §3: "Every rule, every queued run and every card is handled in its own try. If the next slot can not be worked out: `enabled=false`, `paused_reason='broken'`, in one update; go on with the next rule." Test: a broken rule due first, a good one second → the good one is sent.

**2. HIGH: a small text change just after the due time loses that post without a trace.** Up to 30 seconds pass between 08:00:00 and the pick (longer when a tick is slow or the bot was away). `save_post(…, next_run_at)` writes the next slot after *now*, so tomorrow. [T 6]: 0 due rows, 0 runs: not even "missed". For a one-time post the owner gets "That time is already past" for correcting a typo. `set_zone` has the same hole.
→ §3 and §5: "`save_post` leaves `next_run_at` alone when repeat, time, days, date, interval and zone are unchanged. When they do change while `next_run_at <= now`, or in `set_zone`, the old slot is first written as a `missed` run in the same transaction."

**3. HIGH: moved from 08:00 to 20:00, it still goes out at 08:00.** The crash table says "edited: read again next tick". [T 4]: the first take is refused, the next tick takes the same 08:00 run and sends it, although the owner has just read "goes out at 20:00". It then comes at 20:00 too: two posts from one plan. Same with pause: [T 5] paused at 08:00, switched on at 08:40 → the old 08:00 run goes out.
→ "Changing when, changing the channel, or switching off sets this rule's `queued` runs to `skipped` in the same transaction. Only a change of the words lets the queued run go on." Change that row of the crash table and test 2.

**4. HIGH: every deploy can lose a post, and it is avoidable.** The closing bot releases the lock, then awaits a webhook and `bot.close()` (`bot1.py` 992-1016); supervised tasks are cancelled only later, in `main()`'s `finally` (`_runtime_tasks.cancel_all()`). In between the old clock still claims and takes. Its connection is closed, the send raises, the run becomes `unknown`: lost although never sent. (Read from the code, not run.)
→ §3 new step 0: "The close driver calls `scheduler.stop()` **before** releasing the lock and waits at most 5 seconds for the send in hand. `tick` and step 4 also stop when `bot.is_closed()` or stop is set. An error raised before any request left (session closed) puts the run back to `queued`." Add `bot1.py` to PR 1 and test 5.

**5. HIGH: an old bot's stale view can fail a good post and switch the rule off.** Step 3 runs without ownership, in both bots, and "Channel gone: stop at once" trusts the cache. [T 10]: bot B writes `failure` on the queued run, then bot A can not take it. A channel made a moment ago, or a cache that is still filling, stops the rule.
→ "Not in the cache is not gone: ask Discord once with `fetch_channel`. Only a 404 means gone. A guild that is unavailable, or a closing bot, leaves the run `queued`. Failure count and private message happen only when `finish_run` returned true." That last part also stops two private messages.

**6. HIGH: rules switched on by the existing screens never run.** With "NULL = not planned", `set_enabled` must work out `next_run_at`. Two callers use the old one: `setup_operations.py:1440` and `automation_panel.py:282`. The design adds `switch()` beside it and names neither as changed for this. Interval templates (`weekly-server-health-summary`) also have no `start_at`, and the `scheduled_time` templates (`daily-game-prompt`, `daily-readiness-reminder`) have no time, yet become installable once the kind is supported.
→ "`set_enabled` and `switch` share one database write that sets enabled, next_run_at, paused_reason and failure_count. Missing `start_at` = the moment of switching on, saved. `validate_trigger_config` refuses `scheduled_time` without a repeat and a time. The two time templates get 'daily 12:00'." Add `setup_operations.py` to PR 1's files.

**7. HIGH (PR 3): Bloons events contradict the 1-hour rule.** §7 posts an event up to 24 hours after its start; step 2 writes `missed` when more than an hour late, and step 4 refuses `scheduled_for < now-1h`. [T 8]: bot away 3 hours → `missed`. The event key is then used up, so that race is never announced.
→ "For an event `scheduled_for` = the moment it is found; whether it is too old is judged only by the 24-hour rule. The event rule's own `next_run_at` is a look, not a post: it is never `missed`." Also: "a kind added later gets `skipped` runs for its running events, like at switch-on."

**8. HIGH: "Send it now" often does nothing.** It inserts a queued run, but step 4 asks `a.enabled` and a fresh `scheduled_for`. [T 7]: with the old slot time → not sent; on a post the bot stopped or the owner paused → not sent, even with the time right. Those are the posts that have the button.
→ Best: cut it (see Scope). If kept: `scheduled_for = now`; this run skips the `a.enabled` test; only for the newest run of the rule, with status missed/unknown/failure, checked in the same statement and with `guild_id`.

**9. MEDIUM: a new time zone can give a second post the same day.** The 08:00 Amsterdam post went out at 07:00 UTC. At 08:30 the owner picks London: the next 08:00 there is 08:00 UTC, in 30 minutes. The key differs, so nothing stops it. A one-time post can the other way land in the past and vanish (`next_slot` = None).
→ "After a zone change a daily or weekly post that already ran on this local date starts the next day. A one-time post whose new time is past is not changed silently: the screen names it and asks for a new time." And write `set_zone` as: lock the server's rules `FOR UPDATE`, work out, update; not `next_runs` worked out earlier and passed in.

**10. MEDIUM: "every so often" surprises twice.** (a) One hour of grace with a 1-hour interval: 08:00 goes out at 08:59 and 09:00 a minute later. (b) "Every 24 hours" from 08:00 in winter comes at 09:00 after 28 March; a member of staff reads 24 hours as "every day".
→ Grace = the smaller of 1 hour and half the interval. Offer a list only: every 1, 2, 3, 4, 6, 8 or 12 hours. "Every day" covers 24. This also drops the 1-720 number field and its refusals.

**11. MEDIUM: ids from the website.** `save_post` takes a guild, but `begin_sending`, `finish_run`, `switch`, `delete` and `send_again` name only an id in §5. An administrator of server A could send an id of server B.
→ State it: "Each change has `WHERE id=$1 AND guild_id=$2`; channel and role are looked up in that guild; a role id equal to the guild id (@everyone), a role run by a bot, or a channel of another server is refused." Test all three through the control API.

**12. MEDIUM: posts outlive the person who made them.** The design says who gets the message after an administrator loses rights, not what happens to their posts. A demoted administrator's daily role ping goes on and nobody sees whose it is.
→ Keep it running (it belongs to the server), but show "Made by @name" on the post, and show "no longer staff" when that is so. Do not stop it by itself.

**13. MEDIUM: what was typed is lost.** `BaseView` times out after 180 seconds (`views/base.py:164`). An owner who writes a long message and then looks for a channel or a role on a phone loses the text.
→ Edit page `timeout=840` (Discord lets a private answer be changed for 15 minutes), and on timeout the page says "Not saved" with the text still readable. Every pop-up opens on the current values (`test_forms_open_on_stored_values.py` wants that for stored ones).

**14. LOW**
- A late success after `unknown`: finish says `WHERE status='running'`, so a sent post stays "maybe". Allow `running` or `unknown` → `success`.
- HTTP 429 is a 4xx; after discord.py's 5 tries it would count towards the 3 strikes. Treat 429 as "back to queued".
- A double click on Save makes one post but shows "Two posts can not have the same name" after a success. Same name, same content, same maker, within a minute → answer "Saved".
- 20 posts at most: count and insert need one lock per server, otherwise two tabs make 21.
- The ping of a card (embed) must be in the message text; a role named inside an embed never pings.
- With an outage "SuperBot was not online at 08:00" is right; after the clock was off it is not. Say "was missed" without the reason.

## A new owner on a phone
- **The smallest path is not short**: /posts → New post → pop-up → choose channel → Time → pop-up → Save, with three empty menus on the way. → Put the time in the first pop-up: *Message* · *Time (8:00)* · *Name (optional; else the first words)*. The page then opens ready: this channel, every day, that time. Path: **/posts → New post → fill in → Save.** Title moves to "Change".
- The page is exactly full: 4 menus + 5 buttons = 5 rows. Nothing can be added. Show the ping menu only behind **More**, and the days menu only for "chosen days".
- They will type "#general" or "@everyone" in the message: a pop-up does not turn a name into a link, and @everyone pings nobody. → On save: "@everyone in the text will not notify anyone. To notify people, choose a role."
- "Next: today at 08:00" and "Your time zone" are the best protection against a wrong zone. Keep both on the save page.
- "The clock for this is still switched off for the whole bot" is true but frightens the owner of another server. → Do not show 📣 Posts in the hub before the hosting switch is on, except to the bot's owner.

## Scope: what can go
1. **Profile cards → own design, own migration.** This is the second scheduler in disguise: its own due column (`renew_due`), its own pick (`take_due`), its own send marker (`posting_at`) and its own crash recovery (search 200 messages), none of it through claim and take. The rule in `automation_rules` only sets a flag. Also untested: Discord limits edits of messages older than an hour (error 30046), and **every** daily renewal is such an edit, up to 150 in one channel. Try that on the test server before drawing any screen. A cheaper form of the wish: the card renews when the member presses it.
2. **Migration 134 holds PR 3.** Leave out `profile_card_posts`, `renew_profile_cards` and `automation_runs.subject` with its index until they are used. PR 3 brings its own migration. "All of it in PR 1" fixes tables in live servers for a design that may still change.
3. **Send it now**: cut from PR 1. With it goes fault 8 and the only path that repeats a post on purpose. A missed one-time post: "Change" and choose a new time.
4. **Title/embed, `/control/posts/check` (Save already answers with the next time), quiet hours in the rule's zone** (on no screen; leave as is).
5. Keep: role ping, chosen days, once.

## Repo rules
- Layers are right: times in `utils/`, SQL in `utils/db/`, no service imports a view. Moving the scheduler's own `pool.get().fetch` to `due_rules` removes an existing breach.
- Missing in the PR 1 list: `KNOWN_RUN_STATUSES` (`utils/db/automation.py` refuses `missed` and `unknown` today), `setup_operations.py`, `bot1.py`. Add an invariant that the kinds and statuses in Python equal the last CHECK in SQL, like `test_migration_checkpoint_alignment.py`.
- `_SEAM_ERRORS` maps a class name to fixed words. `PostError` with its own words is a new path: catch it before `_seam_error_or_500`.
- PR 1 is too large to check well. Split: **1a** clock repair, migration, Postgres job (no screen); **1b** `/posts`.

## Bloons events: fits, with 7 fixed
Polling a rule and writing one run per event uses the same claim and take, so it is not a second engine. It bends in one place, two identities for one event (key + `subject`). Before PR 3, look at stored events: if one kind never starts twice on one UTC date, a single key `rule:{id}:event:{kind}:{start date}` catches both a new id and a shifted start, and `subject` and its index are never needed.

## Keep as is (attacked, held)
- Two claims at once → one run [T 1]; two takes at once → one [T 2]; a take waiting behind an uncommitted take → none [T 3].
- Next slot saved in the claim's transaction; `running` never repeated; the text says honestly that a post may be lost.
- Delete during the send: the message goes out once, finish changes 0 rows, no error [T 9].
- Migration runs, and runs twice, on top of the real 032 and 033. Number 134 is free on main.
- Timeout after delivery: discord.py's own retries carry the nonce with `enforce_nonce` (`http.py:206-208`), and we never retry. The nonce only covers a few minutes, so "never repeat `running`" must stay.
- Rights: the control API asks for the token and a live member (`_authed_write_context`); `actor_holds_capability` checks administrator in the target server at the moment of the change. A normal member is refused.
- `AllowedMentions` from the chosen role only; no @everyone; no monthly option, so no "31st" problem (a later `repeat: monthly` needs no migration).
- `tzdata` in requirements; order "PR 1 live, then the hosting switch"; the Postgres job.
