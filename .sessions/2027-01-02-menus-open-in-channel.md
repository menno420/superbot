# 2027-01-02 — Menus opened with ! commands show in the channel again

> **Status:** `complete`
> **📊 Model:** Claude

## What happened

The owner, live: the command panels were hidden from people who did not run the command, behind an
"Open privately" button. He wants it off by default, every prefix command opening in the channel for
everyone, slash commands for those who want privacy, and a toggle.

`help.private_menus` (server setting, default off) now decides. Off: the menu is posted, only the caller
can press it, navigation changes it in place. On: the previous behaviour.

## Decisions made alone

- The bot owner's cross-server reports keep the button: worker logs, runtime, health, startup and findings.
- Staff output (word list, moderation history, AI review export) now shows where the command was typed,
  as asked. The toggle or a staff channel covers a server that minds.
- Not changed: the `!setup` wizard and `/myprofile`, which have their own private flows without this button.

## Verification

Full suite on the branch with `main` merged in: the only failures are the ones seen without a local Postgres.
Not tried in Discord. Codex ran three rounds; its findings from the first two are fixed. Its third answered on
`7e5f383c`, before the last fix commit (`43e089aa`), which only had a Gemini check with one false alarm.

## Context delta

- **Needed but not pointed to:** persistent menus deny their own opener on a channel message without a
  panel anchor, so restoring public menus needs the anchor too.
- **🛠 Friction → guard:** `tests/unit/views/test_menus_open_in_channel.py` pins the default.
- **⚑ Self-initiated:** none

## ⟲ Previous-session review

#3009 listed each held PR with its reason, which made this session's start quick.

## 📤 Run report

- **Did:** prefix menus open in the channel by default · **Outcome:** shipped
- **Run type:** `manual`
- **⚑ Owner decisions needed:** none
- **⚑ Owner manual steps:** none
- **⚑ Self-initiated:** none
- **↪ Next:** try `!settings`, `!help admin` and one `!` game menu in Discord with a second account.

💡 Session idea: a test that runs every prefix command with the default and fails on any button-only reply.
