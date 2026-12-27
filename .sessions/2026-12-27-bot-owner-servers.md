# 2026-12-27 — The bot's owner sees the servers they help with on the website

> **Status:** `complete`
> **Run type:** owner-directed

- **📊 Model:** claude · low · feature build
- **📍 Venue:** owner laptop, with the owner.

## ⟲ Previous-session review

It gave servers a choice about their own links, and asked Discord only where somebody made that choice. Its full test run caught
a missing registration that the smaller runs had not. Improvement: run `tests/unit/invariants` with every small run.

## What was done

- The owner missed a server on the website: he is a member there, not an administrator. In Discord he may set the bot up in every
  server he is in since June (Q-0212); the website and `/control/*` only looked at administrators.
- **`/control/servers`** gives those servers, and only to the bot's owner. The website lists them apart, "Run by others".
- **`_is_admin`** in the control API follows the same rule as every other place. The page says that others run this server.
- **Never silent (Q-0227):** a change there gets a plain line in the staff log, also when the log itself is switched off.

## Context delta

- **Discovered by hand:** the audit cards skip settings of Moderation when they would land in the same channel as moderation cards,
  so they could not carry this promise alone.
- **Decisions made alone:** a server without a log channel gets no message; the page says so.
- **Known limit:** a new log channel gets the line, the old one does not.

## 🛠 Friction → guard

`test_only_the_bots_owner_gets_the_servers_of_others`, `test_what_the_owner_changes_elsewhere_is_never_silent`,
`test_a_change_in_a_server_of_others_goes_to_the_bot_only_for_its_owner`.

## 💡 Session idea

Let a server owner see on the control panel who else changed something lately, with a way back.

## 📤 Run report

- **Did:** the above.
- **⚑ Self-initiated:** none
- **⚑ Owner decisions needed:** none
- **↪ Next:** the page for roles and channels, after a picture (Q-0288, step 2).

## 📊 Telemetry

| Metric | Value |
|---|---|
| New ideas contributed | 1 |
| Ideas groomed | 0 |
