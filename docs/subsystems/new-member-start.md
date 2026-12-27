# The start for new members — folio

> **Status:** `living-ledger` (area index). Source wins. Built on 2026-12-25, live since 2026-12-27 (Q-0284).
> Why it is as it is: [the plan](../planning/superbot-server-plan-2026-12-25.md#the-start-in-detail).

## What & where

A public button, **Begin your adventure**, opens the character choice privately. Choosing gives a role, and that role
opens the channels staff picked. Off in every server until an administrator confirms a preview.

### Setting it up

`!startsetup`, or **Start for new members** on `!welcome`. Administrators only.

1. Pick the start channel, the role (**Make the role** makes one), what stays visible and what opens after choosing.
   **Everything else** fills in the last one with all that newcomers see now.
2. **Preview**: which channel changes how, what a newcomer sees, who would lose channels, what is wrong.
3. **Give them the role, then change**, or **Change without the role**. With nobody losing anything: **Confirm**.
4. **Undo** shows what goes back, and asks.

A channel made later is open to newcomers until staff add it. The preview lists every channel a newcomer sees.

### Where it is

| Part | File |
|---|---|
| What would change, pure | `disbot/services/adventurer_start_plan.py` |
| The only writer: choices, permissions, role, undo | `disbot/services/adventurer_start.py` |
| Rows (migration 137) | `disbot/utils/db/adventurer_start.py` |
| The button and its message; the staff pages | `disbot/views/adventurer_start/` |
| The choice itself, with `starting=True` | `disbot/views/mining/character_choice.py` |
| Command, joining, the button under the greeting | `disbot/cogs/welcome_cog.py` |

## Rules & approved structures

- Only *View Channel* changes, for @everyone, the role and the bot. Categories never change.
- Nothing is written that the preview did not show: it is worked out again first.
- Let in before letting out, and save before writing.
- Undo keeps other changes staff made, and leaves a channel alone whose *View Channel* they changed.
- A later reward (coins, a starter pickaxe) goes on the `adventurers` row, once per member and server. The row says when
  they chose; a paid reward needs its own column.

### If something is wrong

- **The button says the start isn't open:** it is off in that server, or was undone.
- **A member chose and sees nothing new:** the role could not be given. The preview says why; then they press again.
- **"Not finished" on the setup page:** the bot stopped halfway. Preview goes on with the rest; undo puts all back.

## Current state

Built and off by default. The next step in the plan is quests, so that a newcomer has something to do after the button.

## Plans / pending approval

[The plan for SuperBot's own server](../planning/superbot-server-plan-2026-12-25.md): quests, roles for games, the mining refresh.

## Ideas

A setup step in the panel, so that staff can do this on the website too.

## Next candidates

Quests remain a candidate. Check [the task list](../NEXT-TASKS.md) for current priority.

## Related docs

[Ownership](../ownership.md) · [the plan](../planning/superbot-server-plan-2026-12-25.md)
