# 2026-12-25 — Repairs in moderation, tickets and logging

> **Status:** `in-progress`
> **Run type:** owner-directed

- **📊 Model:** claude · opus-5.6 · low · bug fixes
- **📍 Venue:** local worktree

How and why, written before the work:

1. Fix each mistake once, in the shared place (service or helper), so the command and the button behave the same.
2. The word filter reads every message first; only the text after a real command's name is judged, so a `!` in front hides nothing.
3. Tickets: one at a time per member when opening, the database decides who closes, and a channel stays when its transcript was saved nowhere.
4. What the bot says follows what Discord really did (deleted, kicked, slowed down, timed out), never what was asked.
5. Log kinds nothing writes to are no longer offered or created; channels a server already chose stay as they are.

Done: audit findings M1-M6, M8-M22 and M24. Not done, the owner's choice: M7 (may a helper with only "Time out members" also
ban and kick through the bot) and M23 (the "online and ready" post in #bot-spam).

- Nothing here was tried in Discord yet.
- Every new test was run without the source change too: 75 fail then, none with it.
- `git stash` is shared by all worktrees: two builders swapped their work for a few minutes. Nothing was lost. Use a patch file.

## 💡 Session idea
A ticket that keeps its channel after closing could get a **Try again** button that saves the conversation and then removes the channel.

## ⟲ Previous-session review
Staff commands working in every channel (#2647) made the word check on commands more important: this session closes that gap.
