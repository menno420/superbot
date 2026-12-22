# 2026-12-22 — a first-time owner's setup, Help that finds things, better speech styles

> **Status:** `complete`
> **Run type:** owner-directed live test and improvement (local only: nothing pushed)

- **📊 Model:** claude · opus-5 · high · code
- **📍 Venue:** owner laptop (Windows), two owner accounts in Discord

## Order

Owner: test SuperBot live from his main and alt accounts in new test servers, and make setup, settings
and speech styles so easy that someone who never used a bot is done in a couple of minutes.

## Running checklist

- [x] Clean baseline on `09bb8bb9`
- [x] Test server A set up as a first-time owner (deployed bot)
- [x] Checks and tests run on Windows
- [x] Setup: acknowledge first, wording, dead ends
- [x] Find by plain words in Help and Settings
- [x] Settings explained per server, channel and member
- [x] Speech styles and private preview
- [x] Recheck of #2501–#2504 (partly: see Live results)
- [x] Full checks, handoff

## Live results (deployed bot = `09bb8bb9`, new server A, owner = the alt account)

None of this session's edits has run in Discord: there is no separate test bot. Everything below is
what the live bot did **before** these edits.

| Journey | Result | What happened |
|---|---|---|
| Setup to a usable server | Partial | Works, but the first press timed out and an #economy-log nobody chose appeared |
| Ticket opened, private, closed | Pass | Private from creation; closing removed the channel. Transcript not tested |
| Second ticket at the limit | Partial | Refused only after the whole form was typed |
| AI on, Bloons question answered | Partial | Silent for the level 0 owner; right answer once the level was 0 |
| Giveaway: start, enter, draw | Pass | Entered, drawn, winner named. No proof channel was set, so prize access was not tested |
| Swear jar: count, tally | Pass | Two words, tally 2 |
| Mining, reward, inventory | Pass | Stone showed up in the inventory |
| Daily coins, economy log | Pass | 500 coins, one log entry |
| 420 reaction | Pass | Ignores "Menno420" and "4200", reacts to a plain 420 |
| Uwulock off during a lock | Pass | Lock ended at once, next message untouched |
| `!uwulock server pirate 2` | Fail | Locked for 10 minutes instead of 2 |
| Find a task in Help | Fail | "block a word" gave "no command or category" |
| Role choice, assigned | Pass | Role made in the hub, menu posted, picked, role really on the account. **Back** on the self-roles page failed every time (fixed here) |
| Level-up announced once | Not tested | No time or no second account |
| Public transcript warning | Not tested | No time or no second account |
| Timed access around expiry and restart | Not tested | No time or no second account |
| Anything as an ordinary member | Not tested | The laptop screen was locked, so the main account could not join |

The three Partial/Fail causes in setup, AI, tickets, Help and uwulock are fixed on this branch and
covered by tests; they still need one look in Discord.

## Coverage

45 features in the registry, 38 completion units. Without a unit: `btd6`, `project_moon`, `casino`,
`community`, `four_twenty`, `games`, `general`, `server_management`, `ux_lab` (the unit README excludes
all but `casino`, whose poker table is the `casino_poker` unit). `setup` is a unit without a registry entry.
Clicked live this session: setup, help, settings, ticket, AI, giveaways, swear jar, uwulock, mining,
inventory, economy, XP rank, 420, role hub. The other features were only covered by the test suite.

## Verification

- Clean baseline on this laptop: 46 failures, all from Windows path separators.
- Whole suite on the final code: 15,042 passed, 66 skipped, 0 failed; quality, strict architecture and mypy exit 0.
- Speech: 38 everyday messages and 15 protected ones per style.

## Decisions made alone

- Server admins skip the AI minimum level. Everyone else still follows it.
- Uwulock is shown as "Speech styles"; command names did not change.
- The economy log channel is only created when the owner picks it.

## Flagged for maintainer

- **Turning a feature off for one channel (offered in setup) is saved and shown, but no command checks
  it.** `command_routing.is_cog_enabled` has no caller on the command path. Proposed as its own session.
- Weak speech lines: Light uwu often leaves a message unchanged; "maybe later" after "no idea" is odd.
- Still acknowledged late on a slow database: `views/hub_children.py`, `views/starboard/config_panel.py`,
  `views/ai/tools/scope_view.py`, `cogs/deathmatch_cog.py`.
- There is no "answer everywhere, but only when mentioned" choice for the AI.
- Private panels expire after 3 to 5 minutes but keep looking usable; pressing one gives Discord's own
  "didn't respond in time".
- The rank picture repeats its numbers in very small text.

## Context delta

- **Needed but not pointed to:** how to run the checks on Windows (`PYTHONUTF8=1`, forward-slash paths).
- **Pointed to but didn't need:** nothing notable.
- **Discovered by hand:** the AI needs two switches, and the second one means "answer every message".

## 🛠 Friction → guard

Six checkers compared `disbot\\x` with `disbot/x` and reported false errors on Windows. They now compare
forward-slash paths (`e0898fdf`), so the full gate runs on the owner's laptop.

## 💡 Session idea

A "first hour" test: a server with nothing stored, its level 0 owner, and the ten tasks an owner tries
first. The AI silence and the giveaway dead end both need an empty server to show up.

## ⟲ Previous-session review

The previous session asked of every switch "does it stop the feature?". The live test shows the mirror
question matters as much: "does turning it on start the feature, for the person who turned it on?"

## 📤 Run report

- **Did:** live test as a new owner, then setup, search, settings, speech, AI and giveaway fixes · **Outcome:** partial
- **Shipped:** no PR: local commits only, by the owner's instruction
- **Run type:** manual
- **⚑ Owner decisions needed:** publish this branch, or not
- **⚑ Owner manual steps:** a separate test bot, if the new screens should be clicked before publishing
- **⚑ Self-initiated:** none
- **↪ Next:** look at the new screens in Discord; per-channel feature switch
