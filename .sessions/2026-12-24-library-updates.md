# 2026-12-24 — the waiting library updates

> **Status:** `complete`
> **Run type:** owner-directed maintenance ("Start the updates")

- **📊 Model:** claude · opus-5.6 · low · mechanical refactor
- **📍 Venue:** owner laptop (Windows), fresh clone

## Done

- **Websites (#2592):** certifi, anyio, fastapi, uvicorn, asyncpg. Closes two critical alerts in the live dashboard.
- **Design system (#2593):** vite, vitest 4, storybook. `npm audit` finds 0. Only builders run these.
- **Bot and checks (this PR):** lower limits of openai, anthropic, aiohttp, prometheus-client, asyncpg and
  python-dotenv; ruff, mypy, pytest and friends in all three places that pin them; the GitHub actions of #2467.
- The 13 dependabot pull requests are replaced by these three.

## Checks

- Both sites started with the new libraries; the public site's pages had the same size as the live ones.
- Type check of the whole bot, and the new ruff changes no file. The full test run is the one on GitHub.
- Each action code was compared with the official release. Dependabot labelled setup-python 7.1.0 as "v6"; corrected.

## Left open

- **Pillow** has one medium alert without a fix (ImageMath). The bot does not use ImageMath.

## Context delta

- **Discovered by hand:** the dashboard's lock file made on Windows would lose `uvloop`. Its header now has a command
  that locks for Linux.

## Decisions made alone

- vitest went to 4 and not 5: the smallest step with a safe release.

## 🛠 Friction → guard

The lock command above. The two website checks also ran older pytest and mypy than the main check; now the same.

## 💡 Session idea

Let small dependabot updates that pass every check merge by themselves. The rule "the first agent that notices lands
it" left thirteen of them waiting since August.

## ⟲ Previous-session review

The stock-take called these updates parked at first and only then looked at the alerts. Look at alerts first.

## 📤 Run report

- **Did:** all waiting library updates · **Outcome:** shipped
- **Run type:** manual
- **⚑ Owner decisions needed:** none
- **⚑ Owner manual steps:** none
- **⚑ Self-initiated:** none
- **↪ Next:** `docs/NEXT-TASKS.md`
