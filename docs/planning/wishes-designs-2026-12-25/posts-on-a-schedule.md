# Posts on a schedule: design (read at main 629b44f5, 2026-12-25)

> **Status:** `plan` — design of posts, Bloons events and cards. The clock (#2653) and `/posts` (#2654) are built from it; the website page and Bloons events are not. Where the [attack](posts-attack.md) or the [plan](../wishes-plan-2026-12-25.md) differs, they win. Read at main `629b44f5`, 2026-12-25. Source code and merged PRs win.

**Recommendation.** Keep `services/automation_*` as the only clock. Repair it so that a post never comes twice, then put one plain screen on it: `/posts` in Discord and "Posts" on the website. Bloons events and renewing cards are two more jobs of the same clock. Three PRs; PR 1 is useful alone.
**Order matters: PR 1 must be live before the owner sets `AUTOMATION_SCHEDULER_ENABLED`.** The code of today would lose and repeat posts (faults 1-4).
**Best argument against.** "Never twice" means a post is sometimes lost: if the bot dies in the second it is sending, it will not try again. For an announcement that is the right side to fail on, and the screen says so. Second: a "send later" option could be built in half the size next to `reminder_service`; but events and cards then need their own loop, which the rules forbid.

## 1. Faults, each checked in the code
| # | Fault | Where | Verdict and fix |
|---|---|---|---|
| 1 | Claim key ends in a uuid | `automation_scheduler.py` `_idempotency_key` | True: never collides. New key without uuid, §3 |
| 2 | Crash between send and saving the next time sends twice | `_dispatch_one`: send, finish, then `update_schedule_state` | True. Next time is saved in the same transaction as the claim, before sending |
| 3 | No `next_run_at` fires at once | `_fetch_due_rules`: `next_run_at IS NULL OR …` | True, **and worse: a kind that has no next time (`manual`, `member_join`, …) returns to NULL and fires again every 30 seconds.** NULL now means "not planned" |
| 4 | **New:** the clock starts before Discord is connected | `bot1.py` runs `spawn_scheduler(bot)` before `_load_cogs()`; executor with `guild is None` returns `would_send_to` = success | A post due during a restart is counted as sent and lost. Wait for `bot.wait_until_ready()`, only pick servers in the cache |
| 5 | **New:** any database error in `claim_run` counts as "somebody else has it" | `utils/db/automation.py` | `ON CONFLICT DO NOTHING`; real errors go up |
| 6 | **New:** two bots overlap at every update | `bot1.py` LP-4 releases the lock before the old bot has closed | So the claim must be safe between processes, not only after a crash |
| 7 | Interval drifts | `now + minutes` | True. Counted from a fixed start |
| 8 | Quiet hours are UTC | `_in_quiet_hours` | True. Read in the rule's zone; not offered on the screens |
| 9 | Missing channel = success | all `skipped: True` returns | True, five handlers. `skipped` becomes a failure |
| 10 | Only the server owner | `_validate_actor` | True. §4 |
| 11 | Five failures switch it off silently | log line only | True. §3 "telling" |
| 12 | Kinds fixed in 032 | CHECK constraints | True. §2 |
| 13 | Time zones | no `zoneinfo` anywhere in `disbot`; no `tzdata` in `requirements.txt`; `ZoneInfo("Europe/Amsterdam")` **fails** in the test Python on this laptop | Add `tzdata>=2026.3` to `requirements.txt`, so Linux and Windows both work |
| 14 | `post_leaderboard_summary` is a placeholder | executor | Fails with "not built yet"; its templates leave the picker |
| 15 | `member_join`, `setup_readiness_below`, `binding_missing`, `channel_inactive` are never started by anything (`execute_rule` has one caller) | | Add them to `UNSUPPORTED_INSTALLABLE_TRIGGER_KINDS`, so nobody can install a rule that does nothing |

discord.py retries a send by itself on 500/502/504/524, but with one nonce and `enforce_nonce` (`http.py:206-208`), so Discord drops the copy. We pass our own nonce, `p{run_id}`.
**Database tests:** only `parity-replay.yml` (started by hand) has a Postgres; the normal checks skip every `*_integration` test. PR 1 adds a small Postgres job for the claim tests, or nothing proves §3.
There are 0 rules in live servers (coordinator, from a backup), so nothing has to be converted.

## 2. Data model
Reused as they are: `trigger_kind='scheduled_time'` / `'interval'`, `action_kind='send_message'`, `timezone`, `created_by`. `schedule` stays unused.
```jsonc
// trigger_config, scheduled_time
{"repeat":"daily|weekly|once", "time":"08:00", "days":[0,3], "date":"2026-12-31"}  // days Monday=0, weekly only; date once only
// trigger_config, interval
{"interval_minutes":360, "start_at":"2026-12-26T07:00:00+00:00"}
// action_config, send_message   (old key "template" = the text)
{"channel_id":1, "template":"text", "title":"", "ping_role_id":null}
// action_config, post_btd6_event (trigger btd6_event, trigger_config {"kinds":["btd6_race","btd6_boss"]})
{"channel_id":1, "ping_role_id":null}
// action_config, renew_profile_cards (trigger scheduled_time daily)
{"channel_id":1, "panel_message_id":2}
```
### `disbot/migrations/134_scheduled_posts.sql`
```sql
-- Migration 134: posts on a schedule, Bloons events and profile cards that renew.
-- Extends automation_rules / automation_runs (032, 033). Forward-only, idempotent.
-- Rollback: deploy older code first. The old CHECKs only fit again after deleting
-- rows of the new kinds and statuses.

ALTER TABLE automation_rules DROP CONSTRAINT IF EXISTS automation_rules_trigger_kind_check;
ALTER TABLE automation_rules ADD CONSTRAINT automation_rules_trigger_kind_check CHECK (
    trigger_kind IN ('scheduled_time', 'interval', 'member_join', 'setup_readiness_below',
                     'binding_missing', 'channel_inactive', 'manual', 'btd6_event'));

ALTER TABLE automation_rules DROP CONSTRAINT IF EXISTS automation_rules_action_kind_check;
ALTER TABLE automation_rules ADD CONSTRAINT automation_rules_action_kind_check CHECK (
    action_kind IN ('send_message', 'assign_role', 'remove_role', 'post_readiness_summary',
                    'post_leaderboard_summary', 'bind_channel', 'create_channel', 'notify_owner',
                    'post_btd6_event', 'renew_profile_cards'));

-- Why the bot itself stopped a rule ('channel_gone', 'not_allowed', 'failed'); NULL when a person did.
ALTER TABLE automation_rules ADD COLUMN IF NOT EXISTS paused_reason TEXT;

-- One Bloons rule and one card rule per server.
CREATE UNIQUE INDEX IF NOT EXISTS automation_rules_one_per_guild_idx
    ON automation_rules (guild_id, action_kind)
    WHERE action_kind IN ('post_btd6_event', 'renew_profile_cards');

ALTER TABLE automation_runs DROP CONSTRAINT IF EXISTS automation_runs_status_check;
ALTER TABLE automation_runs ADD CONSTRAINT automation_runs_status_check CHECK (
    status IN ('queued', 'running', 'success', 'failure', 'skipped', 'missed', 'unknown'));
ALTER TABLE automation_runs ADD COLUMN IF NOT EXISTS scheduled_for TIMESTAMPTZ;
ALTER TABLE automation_runs ADD COLUMN IF NOT EXISTS sending_at    TIMESTAMPTZ;
ALTER TABLE automation_runs ADD COLUMN IF NOT EXISTS subject       TEXT;   -- 'btd6_race:<start in ms>'
ALTER TABLE automation_runs ADD COLUMN IF NOT EXISTS message_id    BIGINT;

CREATE UNIQUE INDEX IF NOT EXISTS automation_runs_subject_idx
    ON automation_runs (rule_id, subject) WHERE subject IS NOT NULL;
CREATE INDEX IF NOT EXISTS automation_runs_open_idx
    ON automation_runs (status, scheduled_for) WHERE status IN ('queued', 'running');

-- Members who chose a card that renews itself. The row IS the choice; message_id is the card.
CREATE TABLE IF NOT EXISTS profile_card_posts (
    guild_id    BIGINT      NOT NULL,
    user_id     BIGINT      NOT NULL,
    channel_id  BIGINT      NOT NULL,
    message_id  BIGINT,
    posting_at  TIMESTAMPTZ,            -- set just before the first send
    renew_due   TIMESTAMPTZ,            -- NULL = up to date
    renewed_at  TIMESTAMPTZ,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (guild_id, user_id)
);
CREATE INDEX IF NOT EXISTS profile_card_posts_due_idx
    ON profile_card_posts (renew_due) WHERE renew_due IS NOT NULL;
```
The server's zone is one guild setting, `SERVER_TIME_ZONE` (`utils/settings_keys/posts.py`). Changing it rewrites `timezone` and `next_run_at` of that server's timed rules in one transaction. `guild_lifecycle` also clears `profile_card_posts`; runs go with their rule.

## 3. Never twice: the protocol
Key: `rule:{rule_id}:due:{next_run_at in ms}`; for an event `rule:{rule_id}:event:{kind}:{entity_key}` plus the `subject`.
1. **Pick.** Bot is ready → `SELECT … WHERE enabled AND next_run_at <= $now AND guild_id = ANY($servers in the cache) LIMIT 50`. A server in an outage is not picked; its post waits or becomes "missed".
2. **Claim**, one transaction: `SELECT … WHERE id=$1 AND enabled AND next_run_at=$2 FOR UPDATE SKIP LOCKED` (no row = stop) → `INSERT automation_runs … ON CONFLICT DO NOTHING RETURNING id` with status `queued`, or `missed` if too late → `UPDATE automation_rules SET next_run_at=<next slot after now>, last_run_at=now`. Commit.
3. **Check** (nothing is sent): read the rule again, find the channel, permissions, role; build the message. Not possible → run `failure`, step 6.
4. **Take**, the one gate before sending: `UPDATE automation_runs r SET status='running', sending_at=now FROM automation_rules a WHERE r.id=$1 AND r.status='queued' AND a.id=r.rule_id AND a.enabled AND a.updated_at=$seen AND r.scheduled_for >= $now-1h RETURNING r.id`. No row = do not send.
5. **Send** once, `nonce="p{run_id}"`.
6. **Finish**: `success` + `message_id`; a clear refusal (HTTP 4xx) `failure`; a timeout, 5xx or lost line `unknown`. Every finish has `WHERE status='running'` (or `'queued'` from step 3).

At the start and at every tick: other `queued` runs younger than 1 hour go to step 3; older ones become `missed`; `running` older than 10 minutes becomes `unknown`.

| The bot dies… | State left | What happens next | Comes twice? |
|---|---|---|---|
| before 2 commits | old `next_run_at` | picked again | no, nothing sent |
| after 2, before 4 commits | `queued` | proven not sent: picked up within the hour | no |
| after 4 commits, before Discord has it | `running` | → `unknown`, never repeated: **lost**, screen says so | no |
| after Discord has it, before 6 | `running` | → `unknown`, never repeated | no |
| database fails at 6 | `running` | same; `next_run_at` had already moved | no |
| two bots at once | one wins the row lock / the update in 4 | the other finds no row | no |
| rule edited, paused or deleted between 2 and 4 | `updated_at` differs / off / row gone | edited: read again next tick. Off: not sent, becomes `missed`. Deleted: run is gone | no |

**Missed while the bot was away.** Back within 1 hour: it still goes out, late. Later: skipped, shown as missed, and the next one comes as planned. Never a pile: five missed times give at most one post. A one-time post that was missed stays on the list with **Send it now**.
**Send it now** (after missed / unknown / failure) inserts a `queued` run with key `again:{old run_id}`: pressing twice, or on the website and in Discord, gives one post. It is the only way a post is repeated, and a person decides it.
**Telling.** Channel gone: stop at once. No permission or refusal: tell the first time, stop after 3 in a row. `unknown` and `missed` do not count as failures. Telling = the list and website show it, an audit line, and one private message to the maker (if still an administrator, else the server's owner); closed messages are ignored:
> **Your post "Good morning" in My Server did not go out.** I can not write in #general any more. Give me the permission "Send Messages" there, or choose another channel with /posts.

**Clock changes** (tried with the European rule; a throwaway script (`times_try2.py`, not kept)): the local time is turned into UTC for each day anew, so 8:00 stays 8:00. A time that does not exist (02:30 on 28 March 2027) goes out at 03:30 that day. A time that comes twice (02:30 on 31 October 2027) goes out the first time only. "Every 6 hours" counts real hours.

## 4. Who may do what, limits, pings
- New capability `server_management.posts.configure`, checked by `governance.capability.actor_holds_capability`: an **administrator** may make, change, pause and delete every post, the Bloons channel and the card channel. A server can still take the right away. The old actions (roles, channels, message to the owner) stay with the server's owner.
- Per server: 20 posts, 1 Bloons rule, 1 card channel with 150 cards. "Every so often" is 1 hour to 30 days. Text 1,800 letters, title 200, name 50 (unique; a double click on Save therefore makes one post).
- Ping: nobody, or **one role**, chosen apart from the text. `AllowedMentions(everyone=False, users=False, roles=[that role] or False)`: "@everyone" typed in the text never pings. @everyone is not offered. A post that comes more than once a day can not ping. If the bot may not ping the role, saving is refused with words.
- With a title the post is a card (embed, needs Embed Links); without one it is an ordinary message. Any text or news channel; a news channel is not published by itself.

## 5. Functions
```python
# utils/schedule_times.py  (new; standard library only, no database, no Discord)
GRACE = timedelta(hours=1)
def zone(name: str) -> ZoneInfo                         # ValueError when unknown
def parse_time(text: str) -> time                       # 8:00, 08.00, 8pm
def parse_date(text: str) -> date                       # 2026-12-31, 31 Dec 2026; 03/04/2026 is refused
def next_slot(trigger_kind: str, config: Mapping, tz: str, after: datetime) -> datetime | None  # strictly after
def upcoming(trigger_kind, config, tz, after, count=3) -> list[datetime]
def in_words(trigger_kind, config, tz) -> str           # "Every Monday and Thursday at 08:00"
def find_zones(text: str, now: datetime) -> list[tuple[str, str]]  # ("Europe/Amsterdam", "Amsterdam, 19:35 now")

# utils/db/automation.py  (changed claim_run → claim_slot; new)
async def due_rules(now, guild_ids, *, limit=50) -> list[dict]
async def claim_slot(rule_id, *, expected: datetime, runs: Sequence[NewRun], next_run_at, now) -> list[int]
async def begin_sending(run_id, *, seen: datetime, now, grace) -> bool
async def finish_run(run_id, *, was, status, message_id=None, error=None, result_summary=None) -> bool
async def queued_runs(guild_ids, *, limit=50) -> list[dict]
async def settle_old_runs(now, *, grace, stuck=timedelta(minutes=10)) -> int
async def save_post(guild_id, rule_id: int | None, *, …, next_run_at, most=20) -> int | None  # insert enabled, or update; None = full
async def last_runs(guild_id) -> dict[int, dict]
async def set_zone_for_guild(guild_id, tz, next_runs: Mapping[int, datetime | None]) -> None
# utils/db/profile_cards.py (new, PR 3): choose, take_away, begin_posting, set_message, mark_due, take_due, renewed

# services/automation_mutation.py  (extended)
async def save_post(self, guild, member, *, rule_id=None, name, channel_id, trigger_kind, trigger_config, text, title="", ping_role_id=None)
async def switch(self, guild, member, rule_id, on: bool)     # on = compute next_run_at, clear paused_reason and failures
async def delete(self, guild, member, rule_id)
async def send_again(self, guild, member, run_id)
async def set_zone(self, guild, member, name)
async def set_events(self, guild, member, *, channel_id: int | None, kinds, ping_role_id=None)
async def set_cards(self, guild, member, *, channel_id: int | None, time)

# services/scheduled_posts.py  (new: what both screens show; the partner of channel_slots.py)
class PostError(Exception): words: str
def clock_state() -> Literal["running", "off", "stuck"]       # stuck = no tick for 3 minutes
async def overview(guild) -> dict                             # the answer of GET /control/posts
async def prepare(rule, guild) -> Prepared                    # raises CannotPost(reason, words); also makes the preview

# services/automation_scheduler.py: tick() = settle → claim → send queued → renew_some(5)
# services/btd6_event_posts.py (PR 3): async def fresh(kinds, now) -> list[ActiveEventHeadline]; def event_embed(event)
# services/profile_card_channel.py (PR 3): show(member), take_away(member), renew_some(bot, most=5)
```

## 6. Control API and website routes
All need the token and a live member; reads and writes check the capability above. Refusals are `400 {"error": words}` from `PostError`; add `UnauthorizedAutomationMutationError` (403), `InvalidAutomationConfigError` (400) and `UnknownAutomationRuleError` (404, "that post is no longer there") to `_SEAM_ERRORS`. Ids and times go as text; the bot also sends "in words" and the next three times, so the website computes no dates.

| Route | Body besides `guild_id`, `user_id` |
|---|---|
| `GET /control/posts` | → `{clock, zone, zone_guess, zones, posts:[{id,name,on,channel,text,title,ping,when,when_words,next:[…],last:{run_id,status,at,link},problem}], events, cards, channels, roles, limits}` |
| `POST /control/posts/save` | `id?, name, channel_id, repeat, time, days, date, every_hours, text, title, ping_role_id` |
| `POST /control/posts/check` | same as save, saves nothing → `{when_words, next}` or the refusal |
| `POST /control/posts/switch` · `/delete` · `/again` | `id, on` · `id` · `run_id` |
| `POST /control/posts/zone` | `zone` |
| `POST /control/posts/events` · `/cards` (PR 3) | `channel_id or "", kinds, ping_role_id` · `channel_id or "", time` |

Website: `GET /admin/{guild}/posts`, `GET /demo/posts`, `POST /admin/{guild}/posts/{what}` through the existing `_edit` (session, CSRF, speed limit). `dashboard/plain.py` gets `posts_view(answer)`, which only orders and words what the bot sent.

## 7. What a server owner sees
### Discord: `/posts`, `!posts`, and a button **📣 Posts** in Server Management (row 1 has room). Private to the person.
```
📣 Posts on a schedule
Messages that SuperBot sends for you, at the time you choose.
Time zone: Amsterdam (it is 19:35 there now)

🟢 Good morning · #general
   Every day at 08:00 · next: tomorrow at 08:00
⏸️ Movie night · #events
   Every Friday at 20:00 · paused by you
⚠️ Weekly quiz · #quiz
   Stopped: the channel is gone. Open it and choose another one.
[ Choose a post…                               ▾ ]
[➕ New post] [🎈 Bloons events] [👤 Profile cards] [🌍 Time zone]
```
Empty: "Nothing planned yet. Press **New post**: write a message, choose a channel and a time, and SuperBot sends it."
While the clock is off, on top of every screen, in Discord and on the website:
> ⏸️ **Posts do not go out yet.** The clock for this is still switched off for the whole bot; only the person who runs SuperBot can switch it on. You can prepare everything now. Posts whose time passes before then are not sent later.

`stuck`: "⚠️ The clock has not moved for a few minutes. Posts may be late."
**New post** opens a form: *Name (only staff see it)* · *Title (optional)* · *Message*. Then one page, which changes as you choose:
```
New post: Good morning
Where:  #general
When:   Every Monday and Thursday at 08:00, Amsterdam time
Next:   Mon 28 Dec 08:00 · Thu 31 Dec 08:00 · Mon 4 Jan 08:00
Ping:   nobody
[ Choose a channel ▾ ]
[ Every day / On chosen days / Once, on a date / Every so often ▾ ]
[ Monday, Tuesday … (only for "chosen days") ▾ ]
[ Ping a role (optional; nobody if empty) ▾ ]
[✅ Save and switch on] [🕗 Time] [✏️ Message] [👁 See it] [✖ Cancel]
```
**Time** form: "At what time? 8:00 or 20:30"; for once also "On which date? 31 Dec 2026"; for every so often "Every how many hours? 1 to 720" and "Starting at". **See it** shows the real post, only to you, pinging nobody.
Saved: "✅ Saved. **Good morning** goes out tomorrow at 08:00 in #general." (clock off: "✅ Saved. It goes out once the clock is switched on.")
**An existing post**: the same page plus "Last time: today at 08:00 · Open it" and [⏸️ Pause / ▶️ Switch on] [✏️ Change] [🗑️ Delete]. Delete asks: "Delete **Good morning**? It will not be sent any more. Posts that went out stay." Last-time lines:
- missed: "The last one was missed: SuperBot was not online at 08:00." [Send it now]
- unknown: "SuperBot stopped while sending the last one. Look in #general whether it is there. It is never sent twice by itself." [Send it now]
- once, sent: "Sent on 31 Dec at 20:00. You can delete it."

Refusals: "That time is already past. Choose a later one." · "SuperBot can not write in #general. Give it Send Messages there." · "You have 20 posts, which is the most. Delete one first." · "Two posts can not have the same name."
**Time zone**: 24 common places with the time there now, plus "Another place…" (type a city; up to 25 matches). First use suggests one from the server's language (nl → Amsterdam) and asks "Is it 19:35 where you are?" [Yes] [No, choose]. Changing: "All your posts keep their time on the clock: 08:00 stays 08:00, now in London."

### Website: `/admin/{server}/posts`, a third link on the server page: "📣 Posts: messages at a time you choose, Bloons events and profile cards."
From top to bottom, one column on a phone: the clock notice · "Your time zone: Amsterdam, 19:35 now · Change" · the posts as cards with an On/Off switch, "Next: tomorrow at 08:00", "Last: today at 08:00, see it", **Change**, **Delete** · **New post**.
The form, in reading order: **What does it say?** (message with a letter counter, title, preview beside it, below it on a phone) → **Where?** (channels; one the bot can not use says so) → **When?** (Every day · Chosen days · Once · Every so often; day buttons, the browser's own time and date pickers; under it live "Next: …" from `/check`) → **Ping somebody?** (Nobody · one role) → **Name for your own list** → **Save**. Without JavaScript it is an ordinary form; only the live "Next" is missing.
Below: **🎈 Bloons events** and **👤 Profile cards**, one box each. The demo has two posts and the Bloons box on.

### Bloons events (PR 3)
> **🎈 Bloons events** · SuperBot posts when a new event starts in Bloons TD 6. Channel ▾ · Which: Race, Boss, Odyssey, Contested Territory ▾ · Ping a role ▾ · [Save] [See an example] [Switch off]
> Saved: "Events that run now are not posted. Next: Race **Dart Attack**, in 2 days."

Post: "🏁 **New race: Dart Attack**" / "Runs until Friday 1 January 2027 09:00 (in 3 days)." / small: "From Ninja Kiwi's event data." with Discord's own times.
**What is a new event:** a row of `get_active_events(("btd6_race","btd6_boss","btd6_odyssey","btd6_ct"))` with a start and an end, start ≤ now < end, started less than 24 hours ago, and no run of this rule with the same `kind:entity_key` **or** the same `kind:start_ms` (subject). So a new end time or a new id for the same event is not a second post; the second index catches the id. When switched on, running events get a `skipped` run. `btd6_event` is left out: that list repeats races and bosses under other ids.
The rule's `next_run_at` = the earliest known start, at most 30 minutes away (the data is fetched every 30 minutes). `claim_slot` writes one run per new event, then §3 as for any post. Names come from `btd6_current_event_service._name/_title` (made public), which already turn "Lych63" into "Lych" and leave out the code of a Contested Territory. Fetching has its own hosting switch: with `btd6_ingestion_supervisor.is_enabled()` false the box says "SuperBot does not fetch Bloons events at the moment, so nothing will be posted." `btd6_version_announce` (new game versions) stays as it is.

### Profile cards (PR 3)
Staff choose a channel and a time (default 08:00). SuperBot puts one message there:
> **👤 Profile cards** · Want your card here? It shows your name, level and rank, and renews itself every day. [Show my card] [Take my card away]

Answers, private: "✅ Your card is here. It renews every day at 08:00." / "Your card is gone from this channel." / "This channel has 150 cards, which is the most." Never a card without the member's own press.
**Renewing = editing the same message**, so nobody gets a notification, the channel stays tidy, and doing it twice is harmless. The id is in `profile_card_posts.message_id`. The daily run only sets `renew_due`; every tick then edits 5 cards, after the posts, so 150 cards never hold up an 08:00 post.
- First post: insert the row, set `posting_at`, send, save the id. Died in between: the next press (or renewal) first looks for the member's card in the last 200 messages and adopts it. If history can not be read: no send, "Ask staff to take the old card away first".
- Message gone (404): somebody removed it. Delete the row, do not post again; the member can press again. Member left: delete card and row. Channel changed: at the next renewal the old card is deleted and a new one placed by the same steps.
- Drawing: `member_card_service.facts(member, viewer=guild.me)` and `picture()`; that viewer keeps a hidden level and rank hidden. The text for channels without pictures (`_in_words` in `views/members/card.py`) moves to the service, because a service may not import a view. **No `MemberCardView` under it**: those buttons stop after 5 minutes.
- The two buttons follow `SignupView`: `@register`, fixed ids, `STANDARD_NAV=False`, open to everybody, `bot.add_view` at the start.

## 8. PRs, files, tests
**PR 1: the clock and `/posts` (L).** Migration 134 (all of it) · `requirements.txt` (`tzdata`) · `utils/schedule_times.py` · `utils/db/automation.py` · `services/automation_{scheduler,executor,mutation,registry,templates}.py` · `services/scheduled_posts.py` · `utils/settings_keys/posts.py` · `views/posts/{list,edit,zone}.py` · `cogs/server_management_cog.py` (the commands; no new subsystem) · `views/server_management/hub.py` · `utils/subsystem_registry.py` (capability) · `views/setup/template_picker.py` (its hosting-variable text) · `views/diagnostic/automation_panel.py` (it reads counters that do not exist, such as `ticks`) · `data/json/command_texts.json` · one Postgres job in `code-quality.yml` · generated files.
**PR 2: the website (M).** `control_api.py` · `dashboard/app.py`, `plain.py`, `templates/posts.html`, `assets/posts.js`, link in `admin_guild.html` · `scripts/export_site_preview.py` (demo) · `docs/operations/`.
**PR 3: Bloons events and cards (L).** `services/btd6_event_posts.py`, `services/btd6_current_event_service.py`, `services/profile_card_channel.py`, `services/member_card_service.py`, `utils/db/profile_cards.py`, `views/posts/{events,cards}.py`, `views/members/{card,card_channel}.py`, `cogs/utility_cog.py`, `guild_lifecycle.py`, the two website boxes.

Tests:
1. `schedule_times`: daily, weekly, once in the past; 28 March and 31 October 2027; every 6 hours after a late tick does not drift; odd dates refused; every offered zone opens.
2. Postgres: two `claim_slot` at once → one run; two `begin_sending` at once → one yes; the same event with a new id → one run; edited or paused between claim and take → no send; `send_again` twice → one run.
3. **One test per row of the crash table**: raise at that point, make a new scheduler, tick 3 times, count sends ≤ 1.
4. Late 59 minutes → sent; 61 → missed; five missed times → at most one; clock switched on after a week → no flood.
5. Bot not ready or server unavailable → nothing claimed. Rule without `next_run_at` → never picked.
6. Channel gone → stopped, told once. No permission → told at 1, stopped at 3. 5xx → unknown, not repeated.
7. Rights: administrator yes, moderator no, capability taken away no, old actions still owner only. Through the control API too.
8. "@everyone", "<@&1>" and "<@1>" in the text ping nobody; only the chosen role pings; an hourly post can not ping.
9. Screens: at most 5 buttons a row and 25 options with 20 posts; the clock notice shows in all three states; website page with and without data, demo, no script.
10. PR 3: running events at switch-on not posted; a longer event not posted again; boss name without number; card edit, 404, member left, hidden level stays hidden, crash after the first send adopts the card.

Live, on the owner's test server only: a post 3 minutes ahead; restart the bot 5 seconds before and 5 seconds after its time; delete the channel; one post made on the website and changed in Discord.

## 9. If there is time for half
PR 1 plus the website list and form. Cut first, in this order: profile cards · "Send it now" · title and card look · ping a role · "every so often". Bloons events are small once PR 1 is there and come before cards. **Never cut:** §3, the Postgres job, the clock notice.

## 10. Only the owner
1. Railway → SuperBot → Variables: `AUTOMATION_SCHEDULER_ENABLED=true`, **after PR 1 is live**. Without it nothing goes out.
2. Check there that `BTD6_INGESTION_ENABLED` is `true` (not checked here), needed for Bloons events.
