# Leaderboards and the scorebook — folio

> **Status:** `living-ledger` (area index). Source + `docs/current-state.md` win.
> **Last updated:** 2026-12-23. Owner-directed: *"Everything should be a proper leaderboard to encourage
> competitiveness … this should be a so called root feature"*. Step 1 of 4 is built.

## What & where

- **Scorebook (the only write seam):** `disbot/services/score_service.py`, `disbot/utils/db/scores.py`,
  migration `116_scorebook.sql`: `score_totals` (all time) and `score_days` (per UTC day).
- **Categories:** `disbot/services/rank_providers.py`, one `RankProvider` each.
- **Screen:** `disbot/cogs/leaderboard_cog.py`: category, detail, period, own place, "Hide me".

- **Pictures:** `disbot/utils/scenes.py` (backgrounds, drawn in code), `disbot/utils/score_pictures.py`
  (podium, quiz banner, quiz result), `disbot/services/score_picture_service.py` (the server's style,
  avatars), `disbot/views/score_style.py` (the style page).

- **Weekly winners:** `disbot/services/weekly_winners_service.py` (when, who, points),
  `disbot/views/weekly_winners.py` (the post and the staff page), migration `117_winner_posts.sql`.

`/leaderboard`, `!leaderboard`, `!leaderboard fishing week`, and the old short names (`!minelb`, `!rpslb`, …).

## Add a score

1. A stat name in `score_service.py`, and `score_service.add(guild, user, STAT, amount, detail=…, conn=…)`
   where it is achieved. Pass the workflow's `conn`: the score then commits with what earned it.
2. A provider: subclass `ScorebookProvider`, set the texts and `stat`, and `detail_label` when it splits
   up. Periods, details, hiding, own place and the picture card come with it.

A record ("how far in one run") is not a score: it has no weeks. Those boards are a `RunProvider`
(`!lb runs` for the quiz, `!lb duelruns` for duels), per level or all levels compared by points.

## Rules

- **A score only goes up.** Selling ore or spending coins never costs a place. The coin board
  shows coins *earned* (work, daily, ore sold, eggs), never bets, gifts or refunds, because two friends could
  make those up. All time was the balance until 2026-12-24 (owner's choice); migration 121 filled the history
  from `economy_audit_log`. Coins held before that log began count as earned. `!rank` still shows the balance next to
  the place.
- **Messages:** only chat that earns XP counts, so one per cooldown, and no commands. Work shifts and staff gifts are not
  messages; `xp.messages` did count those, and the migration took the shifts off.
- **Hide me** (`user_visibility_overrides`, subsystem `leaderboard`; `xp` hides XP and messages only) holds
  on every board, the small ones too (`!fishtop`, `!dextop`, `!counttop`, `!cbattletop`, `!trophies`,
  `!swearjar`, the quiz board) and on `!rank @member`. A new small board uses `score_service.top_shown`,
  also when a member can have several rows. `!rank <category> @member` follows that category's own rule.
  Also left out: the spotlight's level-ups, and the place on `!karma @member`. Scores keep counting.
- A staff reset (`!resetxp`, the mining reset) also takes the member off those boards, week and month too.
  `!resetxp` clears XP and messages; coins stay (owner's choice, 2026-12-24).
- Members who left are not shown once the bot has the whole member list.
- Weeks start on Monday, days are UTC. Days are kept 400 days; totals stay.
- Older all-time boards still read their own feature's table, which also knows levels, losses or species.

## Pictures and style (owner-directed, 2026-12-23)

- A board shows a podium with avatars, places 4 and 5, and the row of the member who opened it. The text
  still lists ten, so nobody needs the picture.
- Every board and quiz topic names its background: `scene` on a `RankProvider` or a `Topic`. A new
  background is one function and one line in `SCENES`; the menus follow.
- One setting per server, `leaderboard.picture_style`: automatic, one background everywhere, plain bars,
  or no pictures. Changing it needs `leaderboard.settings.configure` (admins); the button **Style** under
  a leaderboard and on `!quizadmin` shows an example first and saves only on **Use this style**.
- Without Attach Files in a channel, or when drawing fails, the text goes out alone.
- Seen live (2026-12-23, an ordinary member): the quiz and mining boards, a Norse quiz with a right and a
  wrong answer and its result, a Bloons question. As an admin: the style page (example, save, back to
  automatic) and a quiz with two players, stopped between two questions.
- Next: members choose their own background (some earned by playing), and staff upload one.

## Weekly winners (owner-directed, 2026-12-23)

- Off until an admin chooses a channel: **Weekly winners** under a leaderboard, or the binding
  `leaderboard.winners_channel` (`!settings`; the website shows no bindings). **Show an example** shows this week so far, privately.
- Goes out on Monday from 09:00 UTC, about the week before (Monday to Sunday, UTC). A bot that was down
  still posts until Wednesday 09:00 UTC; after that the week is skipped.
- `winner_posts` holds the weeks that were taken. Taking comes before posting, so a crash skips one post
  and never doubles it. A missing channel or permission does not take the week.
- First place of every ranking with days (crafting is left out: it is part of the game level). Level
  members share a place. Best overall: 3, 2 and 1 points for the first three places of each ranking.
- "Hide me" and members who left are left out, as on the boards. Nobody is pinged; a week without
  scores is not posted.
- Seen live (2026-12-23): the page, the example, choosing a channel and turning off as an admin; no
  button for an ordinary member; `/leaderboard`. Found and fixed: the ✕ in the channel box changed
  nothing (seen working). Not seen live: the real Monday post (first one 2026-12-28).
- The automation template `weekly-leaderboard` is an older placeholder that posts nothing.

## The plan (owner asked for all of it, 2026-12-23)

1. **Built:** the scorebook, the screen, week and month, details, Hide me; new boards for messages, jobs,
   quiz and creature battles.
2. **BTD6 numbers within a server.** Its own yes: a remembered key means "remember my key", not "share my
   numbers". Store only the chosen numbers, never the key; a later no deletes them.
3. **All servers, and server against server.** Off for a member until they say yes, and off for a server
   until its staff say yes. A server ranks by total and by average per active member. XP is left out:
   every server sets its own speed (and so messages need one fixed cooldown there).
4. **Battles and seasons** (weekly winners are built). One server challenges another on one category for some days; the
   other accepts first.

### Names in other servers (decided by the owner, 2026-12-23)

- The default is the member's own name with their server's name. An **alias** is optional.
- An alias is always marked as one, with a mark nobody can type themselves.
- Staff can look up who is behind an alias, against abuse; a look-up is logged.
- An alias passes a name check: no offensive words, and nothing equal to or closely like another member,
  staff or the bot (also with look-alike letters).
- *Agent default, open to change:* only staff of the member's **own** server see the account. Another
  server's staff can block or report the alias.

## Live check (2026-12-23, test server, second account)

Seen: old quiz, message and job scores taken over; topic menu; week empty at first and filled by a real dig;
Hide me and Show me on two boards; `!lb mining week`. Found and fixed: a long value ran over its bar, and
commands counted as messages.

Seen on 2026-12-24 with two members: both on one weekly quiz board with the gap between them; `!rank messages` of
a member who hides XP stays private while their mining rank still shows; `!reset_inventory` takes a member off the
mining board; `!resetxp` clears XP, level and messages, while the coins and the coin place stay.

## Next candidates

1. Step 2 above (off the ranked list since 2026-12-25, kept as [an idea](../ideas/leaderboard-bloons-step-2-2026-12-25.md)). 2. Step 3: fold the counting totals into `score_totals` first (only its days are there).
