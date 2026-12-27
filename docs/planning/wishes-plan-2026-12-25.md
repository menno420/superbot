# Plan for the owner's wishes of 2026-12-25

> **Status:** `plan` — written 2026-12-25 from the code at main `629b44f5`. The wishes are in [`owner-wishes-2026-12-25.md`](owner-wishes-2026-12-25.md), the order of work in [`NEXT-TASKS.md`](../NEXT-TASKS.md). Source code and merged PRs win.

The table records the 25 December order and acceptance targets. Use the later
[website sequence](website-stages-ai-help-plan-2026-12-26.md#the-order-he-chose-on-27-december) for 2c.

**28 December review.** #2653 and #2654 delivered the [clock](../../disbot/services/automation_scheduler.py)
and [Discord post service](../../disbot/services/scheduled_posts.py). A saved draft or scheduled row
does not establish that the hosting switch is on. Verify one disposable delivery, a retry of a queued
run and a crash after sending begins. An ambiguous run becomes `unknown` and must not be sent again.
The panel should reuse validation, permissions, time handling and mention restrictions. Verify edits in
both directions. Keep profile renewal behind its edit trial and reuse the clock as described in §4.

For §6, start with [Server check](../../disbot/services/server_check.py) and
[Awareness](superbot-awareness-2026-12-26.md). Avoid a parallel diagnostic service.
For §7, refresh usage and stored overrides before removing a choice.
File names are under `disbot/` unless they start with `dashboard/`. Sizes: S part of a session, M one session, L several.

| # | Part | What the owner sees | Size | Depends on | Done when |
|---|---|---|---|---|---|
| 1 | Confirmed bugs | Bets, tickets, moderation, Bloons, setup, AI and website do what they say | L | nothing (being built) | every bug in part 1 has a failing-then-passing test, and the serious ones were pressed live |
| 2a | The clock, repaired | Nothing yet | M | nothing (being built) | crash tests pass on a real Postgres in the normal checks |
| 2b | `/posts` in Discord | Write a message, pick a time, done | M | 2a, hosting switch 1 | a post survives a restart just before and just after its time, once |
| 2c | Posts on the website | The same list and form on a page | M | 2b | a post made there is changed in Discord and the other way round |
| 3 | Bloons events by themselves | A post when a race, boss, odyssey or contested territory starts | M | 2b, hosting switch 2 | one real event was posted once, and a restart did not repeat it |
| 4 | Profile card that renews itself | A channel with a card for each member who pressed the button | M | 2b, a short trial | cards renewed two days in a row on the test server |
| 5 | Ready-made servers | `/setup`, pick one of four kinds, see the list, Make it | L | setup bugs of part 1, part 3 | an empty, a full and a low-rights server all end as the list said |
| 6 | AI as a helper | "Why does nobody get a welcome message?" gets the real reason | M | setup and AI bugs of part 1 | the free tests below pass on three made-up servers |
| 7 | Fewer settings | Seven settings fewer, no empty log channels | S | log bugs of part 1 | no stored choice of any server changed |

**If time is short:** stop after a finished row. 2b, 3 and the first three AI improvements give the most for the least.

## 1. Bugs
- Games: pull request #2649 (bets taken twice, invisible challenges, old buttons, the full inventory).
- Moderation: words that slip past the filter with `!`, `*` as a banned word, double tickets, the owner being refused, alerts and logs that say something worked when it failed.
- Bloons: commands that do not exist, machine text in answers, unreadable scores, rejected strategies that stay visible.
- Setup, AI, website: double presses, one tap that switches all commands off, an empty channel menu that removes earlier choices, silence when the AI fails, "Saved" for a channel the bot can not write in.
- Two that the AI design found: (a) The AI treats the server owner as an ordinary member: `TIER_RANK` in `services/bot_guide.py` has no `server_owner`. Give it 4, the same as administrator, never 5 (the bot's own owner). (b) `services/setup_essentials.py` calls greeting and log "done" when only their switch is on; done must mean a channel is chosen.

## 2. Posts on a schedule
**Never twice.** One clock, `services/automation_*`. For each rule that is due:
1. **Claim** in one database step: write the run under the key `rule:{id}:due:{planned time}` and move the rule to its next time.
2. **Check** the channel, rights and role; nothing is sent yet.
3. **Take**: the run goes from `queued` to `running` only if the rule is still on and unchanged. No row changed means do not send.
4. **Send once**, then write `success`, `failure`, or `unknown` when nobody can tell. `running` is never repeated. So a crash in the very second of sending loses that post; the screen says so. That is the right side to fail on.

**Accepted from the review of the design, all in 2a:**
- Each rule is handled on its own; a broken one is switched off with a reason and never holds up other servers. Changing only the words keeps the planned post. Changing time or channel, pausing or a new time zone drops the waiting run; a time that already passed is written down as missed.
- On shutdown the clock stops **before** the bot gives up its lock (`bot1.py` releases the lock first today). "Not in memory" is not "gone": ask Discord once, only a 404 means gone. Discord saying "too busy" puts the run back.
- Rules that existing screens switch on (`setup_operations.py`, `views/diagnostic/automation_panel.py`) get a next time too.
- Late: still sent within 1 hour, or half the interval if that is shorter. Later is "missed". Never a pile. After a change of time zone, a daily or weekly post that already went out today starts tomorrow.
- Every change names the rule **and** the server, so nobody can touch another server's post. The migration holds only what 2a uses. Events and cards bring their own. Take the next free number when merging.
- `tzdata` goes into `requirements.txt`; Python and database lists of kinds and statuses are compared by a test.

**The smallest path:** `/posts` → **New post** → one form (*Message*, *Time*, *Name, optional*) → a page that is ready to save: this channel, every day, that time, "Next: tomorrow at 08:00", your time zone → **Save**. Everything else is behind a menu: another channel, chosen days, once on a date, every 1, 2, 3, 4, 6, 8 or 12 hours. One role may be pinged, behind **More**, only for posts that come at most once a day.
- Administrators may do this (choice A). At most 20 posts. `@everyone` never pings, and saving says so. The screen keeps text for 14 minutes. A post stays when its maker leaves the staff; the list then says who made it and "no longer staff".
- A post that fails is shown in the list and told once in a private message; gone channel stops at once, refusals after 3.
- The **Posts** button in the menu appears only when the clock runs. Until then `/posts` says "Posts do not go out yet".
- **Cut:** "Send it now", titles and coloured cards, the separate check route, monthly posts, quiet hours on the screen.

## 3. Bloons events
- One rule per server: a channel, which kinds, a role to ping if wanted. The rule looks at the event data at least every 30 minutes and writes one run per new event, then claim and take as above.
- New means: started, not ended, started less than 24 hours ago, and not posted before, also when Ninja Kiwi changes its id or end time. Only the 24-hour rule decides what is too late; the 1-hour rule does not apply. Events already running when it is switched on, or when a kind is added, are not posted.
- First look at the stored events: if a kind never starts twice on one date, `rule:{id}:event:{kind}:{start date}` is enough as a key and no extra column is needed. The general `btd6_event` list is left out: it repeats races and bosses. Announcing new game versions stays as it is.

## 4. The profile card
**Decision: build it small, on the one clock.** The first design was a second scheduler (its own due times, picking and crash repair). That is cut.
- Staff choose a channel and a time. The bot puts one message there with **Show my card** and **Take my card away**. No press, no card.
- One daily rule per server, planned and claimed like any post. Its action walks the list of cards once and **edits** each message, one by one, beside the clock so an 08:00 post never waits. Editing notifies nobody, and doing it twice is harmless. One small table: server, member, channel, message, last renewed. No due column, no send marker, no search through old messages.
- A restart halfway: the rest renews the next day. A card somebody deleted is not made again. A member who left, or pressed Take away, loses the card. A hidden level stays hidden.
- At most **25 cards per server**. If the bot dies between placing a first card and saving it, one loose card can stay; staff can delete it.
- **Trial first, before any screen:** Discord limits edits of messages older than an hour. Edit 25 day-old messages in one channel of the test server. If that fails, replace the card silently (new one without notification, then remove the old one). If that also fails, this part waits and the owner is told why.

## 5. Ready-made servers
New `services/server_templates.py` and `views/setup/server_template.py`; a button **Ready-made server** on the first `/setup` screen. 🔒 = only staff see it, 📢 = members only read.

| Kind | Channels, made only when missing |
|---|---|
| 💬 Community | general (chat only), welcome 📢, games (everything; winners of the week), mod-log 🔒, server-log 🔒 |
| 🎮 Games | general (chat only), welcome 📢, mine (mining), wilds (fishing, creatures, farm), arena (duels, cards), adventures, winners 📢 (every Monday), mod-log 🔒, server-log 🔒 |
| 🎈 Bloons | general (chat only), welcome 📢, bloons (Bloons), bloons-news 📢 (new versions, and events when that works), games, mod-log 🔒, server-log 🔒 |
| 🏡 Friends | general (chat only), games (everything; winners), mod-log 🔒 (all logs) |

- Switched on, only where never chosen: spam and mass-ping filter, telling members why staff acted, the staff log without message texts; Community also blocks invite links. A template never switches anything off. The full list comes first, nothing happens before **Make it**, and if the server changed meanwhile the new list is shown instead.
- An existing channel is used only on an exact name, and is never renamed, moved, restricted or opened. A log everyone can read is not used. A saved choice always wins; something switched off for the whole server stays off.
- Pressing twice makes one set. After a restart it names what is left and waits for a press. The record is one row in `guild_settings`. **Undo** asks first, deletes only empty channels it made itself, and stops the Bloons events it switched on.
- Settings go through `setup_operations.apply_operations`, channels through `ChannelLifecycleService`, "what works where" through `command_routing.set_place`. Website: one line that points to `/setup`. Making channels from the website waits.
- **Cut:** "Change a line", "My own channels", faster levels. **Clean-up after it works:** remove the seven old presets (they make nothing) and `preset_select.py`; let `ServerTypeStep` stop overwriting saved choices.
- **One owner per file:** 2a only keeps the old single-rule templates valid. Part 5 points **Choose Preset** at the new screen, then removes the templates and presets together, after checking saved drafts. Nobody else edits `automation_templates.py` or `template_picker.py`.

## 6. The AI as a helper
1. **The owner counts as an administrator** (moved to part 1).
2. **A checkup of this server**: `services/server_checkup.py` gives lines "part, state, why, fix" for welcome, logs, help desk, spam filter and roles. States: works, off, not chosen, blocked, could not check.
3. **Where commands work**: counts, at most 15 names per reason. Move the rule out of `control_api._guild_places` so website and AI agree.
4. **Look first, then answer**: a question about this server must use 2 or 3; otherwise the AI says it can not see it.
5. **What changed here**: who changed which setting and when, never the values. Last, and first to drop.
- Only real administrators get 2, 3 and 5, checked again inside the tool: "Manage Server" alone is not enough. Answers are public, so a private channel is called "a private channel".
- **One checkup, not four.** The website's attention lines (`dashboard/plain.py`), `setup_essentials` and the setup diagnostics each judge the same things today. The checkup becomes the source; the website reads it through the control API and its own rules go. Until then, add no new attention rules there. Free test: 25 questions in Dutch and English on an empty, a very large and a low-rights made-up server.
- **Cut:** reading uploaded videos. The honest "I can not watch this" is a bug fix in part 1.

## 7. Fewer settings
Remove, because no server uses them (no stored value, no channel chosen, no change in the history):
1. AI audit log channel (nothing is ever sent there). 2. Tournament entry fee for blackjack, stays 0. 3. The same for rock-paper-scissors. 4. Seconds per duel move, stays 60. 5. Wait between thank-you points, stays 1 hour. 6. Thank-you points per day, stays 10. 7. "Winners get a proof channel" merges into the choice of how long, with Off.
- Log channels for debug, info, warning and error receive nothing, but 4 servers chose one: stop offering and making them, keep the stored rows, show those servers one line "Nothing is sent here". Do this with the log fixes of part 1.
- **Cut:** merging the AI memory choices (could make a server start reading history), merging the welcome switches, moving thank-you points to Features, new defaults. Protection settings are not touched.

## The owner's choices (answer like "1A 2A"; the default counts until then)
1. **Who may plan posts?** A = every administrator (default). B = only the server's owner, as in the code now.
2. **Profile cards:** A = the small form above, 25 cards (default). B = leave it out for now.
3. **Test the AI helper with real AI questions?** A = only the free tests (default, costs nothing). B = also once with the real AI; a few cents by estimate, with a stop at $1.
4. **A helper who may only time members out can also kick and ban through the bot.** A = kick and ban need that right in Discord or your chosen
   staff role. B = leave it (default until you answer, because helpers who ban today would lose it). A is the advice.
5. **Bloons strategies:** staff of any server can publish a member's text to every server with the bot. A = only you publish to all servers (advice).
   B = leave it (default until you answer).
6. **Blackjack against each other:** the second player sees the first one's result before choosing. A = hide it until both are done (advice). B = leave it (default).
7. **"Online and ready to rumble!"** is posted in #bot-spam of every server after each update. A = stop it (advice). B = leave it (default).
8. **Making videos:** A = not now (default). B = yes; then name a monthly amount first. No price per clip is known here.

## Hosting list (only the owner; Railway → SuperBot → Variables)
1. `AUTOMATION_SCHEDULER_ENABLED=true`, **only after 2a is live**. Without it no post, event or card goes out.
2. `BTD6_INGESTION_ENABLED` must be `true` for part 3. The code's default is off.
3. `AI_TOOLS_ENABLED` must be `true` for part 6. The code's default is off.

## Risks and what was not checked
- Several builders work at once: parts 2, 5 and 7 all touch setup and automation files. Merge the bug fixes first; start from fresh main each time. A new required database test makes every merge slower. Keep it to the clock's own tests.
- Not checked: the three live hosting values; the edit limit for old messages; how long nine new channels take; whether real event ids or starts change; the live website panel after signing in; how often the real AI follows improvement 4.
- Checked in the code: the clock's faults, the shutdown order, the owner's missing rank, the broken presets, the overwriting setup step, the unused log kinds, the unread AI log channel, and the settings counts against the backup of 2026-12-24 (18 servers).
