# 2026-12-23 — SuperBot as an ordinary member: refusals that answer

> **Status:** `complete`
> **Run type:** owner-directed live test and improvement (merged on the owner's word, then checked live)

- **📊 Model:** claude · opus-5.6 · high · code
- **📍 Venue:** owner laptop (Windows)

## Order

Owner: use SuperBot as an ordinary member and as the owner of a brand-new server, and fix what is wrong.

## Shipped

- Every refused command, typed or `/`, gets one plain answer that names the missing permission. Before, about
  200 staff commands stayed silent, and a refused `/` command showed "The application did not respond".
- `/btd6 strat pending`, `/btd6 events refresh-source`, `strategy-audit` and `why-no-response` now need Manage
  Server. The first two were only marked with `default_permissions`, which Discord ignores inside a group.
- The message clean-up no longer answers for the command gates. It told members that staff commands "are
  disabled in this channel", and only once per ten seconds.
- The log of a strategy is only shown in a server the strategy belongs to.

## Whole-bot tests

`tests/unit/invariants/test_member_refusals.py` loads every command and refuses it as a member: exactly one
answer each, the answer says what is missing, and no staff mark where Discord ignores it.

## Live results

- `!botinfo` and `!help ban` (the label of #2543) seen working on the deployed bot, as the owner.
- The deployment of #2544 is fine: it reported success and only then turned "inactive", because the late
  report of the one before it came in after it.
- As a member and in a new server: see the follow-up card of this date, or `docs/NEXT-TASKS.md` item 1 while
  that does not exist.

## Context delta

- **Needed but not pointed to:** `EXTRA_OWNER_USER_IDS` (Q-0245) can make the second account a bot owner, so
  a test "as a member" with it proves nothing until that is ruled out.
- **Pointed to but didn't need:** nothing notable.
- **Discovered by hand:** `MissingPermissions` is a `CheckFailure` in discord.py; the early return for the
  second swallowed the answer for the first.

## Decisions made alone

- The refusal names the permission. It tells a member nothing Discord does not show already.

## 🛠 Friction → guard

`ruff format tests` rewrites hundreds of files, because the repo only formats `disbot`. Use
`scripts/check_quality.py`, which knows the right paths.

## 💡 Session idea

Run the same probe per role (member, moderator, manager) and print who may use what, as a page for owners.

## ⟲ Previous-session review

It asked whether each command can be found. This one asked what happens when you may not use it.

## 📤 Run report

- **Did:** whole-bot check of what a member meets, and the fixes · **Outcome:** shipped
- **Run type:** manual
- **⚑ Owner decisions needed:** none
- **⚑ Owner manual steps:** none
- **⚑ Self-initiated:** none
- **↪ Next:** the same as a member, live
