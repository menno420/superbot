# 2026-12-25 — A Channels page in the control panel

> **Status:** `complete`
> **Run type:** owner-directed

- **📊 Model:** claude · opus-5.6 · low · feature build
- **📍 Venue:** owner laptop (Windows)

## Done

- `/admin/{server}/channels` and `/demo/channels`: every channel and category, what works there and why, a choice per
  feature, seven ready-made types with a preview and a way back, and where the AI answers. [Design](../docs/planning/superbot-server-plan-2026-12-25.md#design-of-the-channels-page).
- The bot can now remove a choice again (`command_routing.set_place`); before, a channel could never follow the server
  once it had a choice.
- Protection can not be switched off for one channel or category through the control API.
- After the review, in a cloud session: the page now says so when one part of a feature (one cog, such as `BTD6OpsCog`)
  has a choice of its own, which the bot puts before the feature's.
- When the bot refuses a change, the website gets plain fixed words; the exception's own text stays in the log (found by
  the security scan, which holds the merge while it has a warning).

**Decisions made alone:** Mining stays off in Arena and Adventures, so `!character` works in the Mine only. A type leaves
levels, points, tickets, giveaways and sign-ups alone. The way back is kept in the browser, not in the bot. The demo has AI on.

**Known limits:** the real-database test of saving and undoing runs only where `DATABASE_URL` is set, so not in the checks on
GitHub. The way back is only in the browser that made the change. Discord's own setup still allows moderation off per channel.

**Context delta:** needed but not pointed to: `command_access` is a second lock per channel, next to routing.

## ⟲ Previous-session review

The menu session moved features under bigger menus. That is why the types name features one by one: a menu switched off
takes everything under it along.

## 💡 Session idea

Let a member who has a channel made pick one of these types for it. The types live in the bot already.
