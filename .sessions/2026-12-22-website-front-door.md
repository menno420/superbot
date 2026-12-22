# 2026-12-22 — the website is for visitors and server owners now

> **Status:** `complete`
> **Run type:** owner-directed build

- **📊 Model:** claude · opus-5.6 · high · code
- **📍 Venue:** owner laptop (Windows)

## Order

Owner: the website is the bot's business card. A stranger should see what the bot does and want it; somebody
who has it should find their server's controls easily. It may go online once it "looks, feels and functions
as intended"; costs are looked at after about a month.

## Walked before and after, desktop and phone, as three people

| | Before | After |
|---|---|---|
| Newcomer | Home counted commands; nothing to try; 10,363 px long on a phone | One sentence, a preview with the bot's real answers, 3,483 px |
| Looking for one command | 378 rows, half with "in progress", sub-commands without their first word | 310 full commands by job; "give someone a role for an hour" finds `!temprole` |
| Server owner | "stop spam" and four more everyday questions: 0 to 5 hits, by the bot's own names; channels by ID number | All found; channels and roles by name; what needs attention on top; a demo server |

## Done

- Public site: home with preview, `#/start`, `#/manage`, `#/do/<job>`, commands by job, honest status page.
- Control panel: one page per server in plain words (`plain_settings.json`), saves in place, `/demo`,
  developer pages only in the bot owner's menu, own stylesheet instead of the Tailwind script.
- Bot: the control API also sends channel and role names, and which settings want one.
- Exporter: commands carry their full path and who may use them, read from the code.

## Bugs fixed

- The status page said "all operational" without checking anything.
- Sub-commands with the same name in one file showed each other's description.
- "Report a problem" ended at a form that does not accept anything; it now leads to GitHub until it does.

## Still open

- The Bloons import fails to read `races` and `bosses` every hour (`parse_exception`, since before today's
  database work). Everything else imports.
- The Discord login needs its keys on the website's service; only the owner can enter those.
