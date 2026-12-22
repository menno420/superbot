# 2026-12-22 — the known problems from the live test

> **Status:** `complete`
> **Run type:** owner-directed follow-up: fix what the live test of #2508 and #2509 left open

- **📊 Model:** claude · opus-5.6 · high · code
- **📍 Venue:** owner laptop (Windows)

## Order

Owner: "you can continue with fixing the known problems."

## What changed

| Problem | Now |
|---|---|
| A feature turned off for a channel kept working: saved, audited, never asked | One decision (`command_routing.switched_off`), asked by the prefix gate, the slash gate, governance visibility (help, hubs, routed buttons) and the message pipeline |
| Private pages kept dead buttons | `core/runtime/expired_panels.py` answers any press no view handles |
| No "everywhere, only when mentioned" for the AI | `ai_guild_policy.mention_only` (migration 110), written directly to the AI rules: Q-0063 froze the settings projection |
| Hub children, starboard page, AI tools page and duels answered after their work | They acknowledge first |
| Light speech left most sentences as typed; "idk maybe later" ran two sentences together | Light adds an opening or closing line; shorthand gets its comma |
| Rank picture unreadable and shown twice | Larger text, numbers once, and read out for screen readers |
| Giveaway settings titled "Proof Channel" | "Giveaways & Prizes" |

## Choices made here

- Games, Community and Utility are menus, so turning one off covers its children. Economy and
  Moderation are features themselves: only what cannot work without them follows.
- Automod, image moderation and cleanup keep running where a feature is off.
- Help, Settings, Administration and the AI cannot be turned off this way; the AI has its own page.
- The website writes one row per cog; those count too, and the newest wins. Its own page still
  shows a feature as on when it was turned off through `!setupadvanced`.
- Servers with saved choices will see them take effect for the first time.

Not tested live yet.
