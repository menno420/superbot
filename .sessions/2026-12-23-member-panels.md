# 2026-12-23 — SuperBot as an ordinary member: panels opened from Help

> **Status:** `complete`
> **Run type:** owner-directed live test and improvement (merged on the owner's word, then checked live)

- **📊 Model:** claude · opus-5.6 · high · code
- **📍 Venue:** owner laptop (Windows), the owner's second account in Chrome, an ordinary member of
  "SuperBot Test 2026-12-21" (no roles; the bot shows it no staff groups, so it is not an extra owner)

## Shipped

- **Counting:** the panel checked nobody. A member could open it from Games and switch counting on in any
  channel, reset it or stop it. Proven live in #qa-social and undone. Members now only look; every control
  checks the rights when pressed.
- **Word chain:** the check covered the whole panel, so "Back to Games" refused a member too.
- **Way back:** panels that redraw themselves lost the Back button (Counting, and Community Spotlight after
  Games → Back). Every member panel now brings its own.
- **XP and Tickets** no longer show members staff buttons that only refuse. Tickets hides the transcript channel.
- **User Info** no longer says "Offline" and "None" about everybody: the bot gets no presence data.
- The swear jar tells a member that staff can turn it on.

## Whole-bot test

`tests/unit/invariants/test_member_panels.py` opens every member panel as a member and as an administrator. It
fails on the old code for Counting and Word chain.

## Tried live as a member (before these fixes)

| Group in `!help` | Result |
|---|---|
| Games | Every game's menu opens and returns, except Counting and Word chain (above). Games not played to the end |
| Economy | Daily, Work and a job pass. Shop, Inventory and Treasury not yet |
| Community | XP, Karma, Swear jar, Tickets, Spotlight, Leaderboard open. No ticket opened yet |
| Utility | Server Info, User Info, Avatar, Invite, General, Trivia, 420 and the 8-Ball form open. Poll and Remind Me not yet |
| BTD6 | The menu opens; Admin refuses a member; Status, Live Events and Strategy open. Nothing deeper, no questions asked |
| Project Moon | not yet |
| Staff groups | Not shown to a member, which is right |

## Context delta

- **Needed but not pointed to:** the second account owns the UX test servers A and B; to be an ordinary member it
  had to join the first test server.
- **Pointed to but didn't need:** nothing notable.
- **Discovered by hand:** a panel reached from Help skips the check on its typed command.

## Decisions made alone

- A member sees which counting games and word chains run, without the controls, rather than no panel at all.

## 🛠 Friction → guard

A menu command with a staff check and a Help hook without one looked fine in both places. The new test compares them.

## 💡 Session idea

Let the test press every control with the database replaced by a recorder, and list what a member can write.

## ⟲ Previous-session review

The refusals card covered typed commands. The larger hole was one click away from Games.

## 📤 Run report

- **Did:** walked the member menus live and fixed what was wrong · **Outcome:** shipped
- **Run type:** manual
- **⚑ Owner decisions needed:** none
- **⚑ Owner manual steps:** none
- **⚑ Self-initiated:** none
- **↪ Next:** see these fixes and #2545 live as a member, the parts marked "not yet", then a brand-new server
  (not joined: the bot gets Administrator there, so the owner says yes or clicks). The owner ended the session early
