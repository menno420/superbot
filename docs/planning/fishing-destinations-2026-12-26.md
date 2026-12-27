# Verified fishing destinations

> **Status:** `reference`

## Fishing refusal pilot · 26 December

[Command guidance #2711](https://github.com/menno420/superbot/pull/2711) supplies the read-only prefix decision. [Fishing #2712](https://github.com/menno420/superbot/pull/2712) merged after #2711. The [checks](../../tests/unit/services/test_fishing_destinations.py) cover revocation and route changes. Live evidence remains separate.

### Where a link can appear

The prefix guard owns admission and feature denials. The later governance guard owns visibility denials. Each can append one mention to its own existing feedback. Quiet responses stay quiet. No additional messages, DMs, command retries or permission changes. The name-based governance redirect and generic routing suggestions are retired for all commands. Other features receive plain feedback until they have an action-specific validator.

The registered schemas expose no fishing channel binding. The pilot takes only explicitly enabled fishing or games channels and the command-access allowlist. Selected-channel mode constrains the candidates. Prefer explicit fishing or games choices, then sort by ID. Inspect at most 24 and return one. Do not infer intent from a channel name. A new fishing binding requires a precedence review and a test update.

Only public, non-age-restricted guild text destinations qualify. The requester and bot must be able to view and send, and the bot needs embeds. Check default role access and reject hidden audience exceptions. Skip missing categories, threads, forum parents, deleted resources, stale guild/member references, the origin and visited IDs. Reuse server visibility, command admission, effective category and channel routing, dependencies, Help presentation and governance. Check current energy, active casts and available species without rolling or spending. Unknown evidence leaves the original response unchanged.

### Remaining disagreements and next session

- Verify the typed ban path against the native-only actor and the separate configured grant. Direct checks, the moderation menu and the later visibility policy differ. Keep conditional explanations until all gates agree.
- Compare the loaded roles hub with the rolemenu registry entry, Help action scope, Finder panel permissions, Guides and Settings writers. Add a table-driven parity test with real override storage and click-time revocation. Keep member controls and admin settings separate.
- Extend read-only decisions to slash and panel actions. Preserve private recovery, quiet cleanup and presentation preferences. Check actual Discord application overrides and public/private delivery in a disposable guild only with authorization.
- Add the next destination adapter only after testing its binding, public effects and member-specific limits. Then address the setup advisor's schema and preview gaps under the [approved plan](superbot-awareness-2026-12-26.md). External setup advice remains limited to previewed public structure and selected names.

Evidence is offline. Discord caches can change after a recommendation. All execution paths still recheck their own policies. No deployment, live server edit, Showcase interaction or paid model call was made.
