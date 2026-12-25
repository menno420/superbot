# 2026-12-25 — what an ordinary member ran into

> **Status:** `complete`
> **Run type:** owner-directed

- **📊 Model:** claude · opus-5.6 · low · bug fix
- **📍 Venue:** owner laptop (Windows) and Discord in Chrome, as MennoTest420

## Found by using the bot as a member, and fixed

- **Mass pings.** The bot was built without a rule about pings, so `!remind 1 @everyone` let any member ping the whole
  server through it. Off for the whole bot now; a ticket and a tournament name the one role they mean.
- **Polls.** The tenth answer used an emoji that does not exist, and the form waited for all reactions, so it hung.
- **Reminders** lived in memory: every update of the bot lost them all, silently. Kept in the database now, at most 25
  waiting for each member; a late one says when it was for, and without its channel it comes in private.
- **`!utility`, `!admin`, `!moderation`, `!server-management`** answered "Command not found" while `/utility` worked.
  They work now, and any other command that only exists with a slash says so.
- **Invite** looked at the rights in the server, not in the channel.
- "ctx=btd6_hub:main" is gone from every Bloons menu. Picture limits say when they end in the reader's own time.

Whole-bot tests: `tests/unit/invariants/test_member_round_2026_12_25.py`.

## ⟲ Previous-session review

The questions for the AI were tested with mocks and a replay; ten minutes as a member found more than either.

## 💡 Session idea

Walk every button of every menu as a member in a test and flag the ones that only refuse.
