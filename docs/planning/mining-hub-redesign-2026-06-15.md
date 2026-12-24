# Mining hub redesign — declutter + grid Mine + open-world Explore (2026-06-15)

> **Status:** `historical` — closed in the 2026-12-24 stock-take: the work it describes is built, or was replaced by what is live.
> *Earlier status line:*  — owner-directed, live design session 2026-06-15 (Galaxy Bot#6724 test
> server). Captures the agreed information architecture so the build is turn-key. Cross-check
> source before implementing; the owner is the designer.

## Why

The mining hub grew to **16 buttons on one panel** ("way too much stuff on one game panel" —
owner, with screenshots). It must split into dedicated sub-hubs so the main panel is scannable
and each area has room to grow.

## Decision — Option A "Production hub" (owner-picked from rendered mockups)

Compared three layouts as image mockups; owner picked **Option A** ("best looking so far"),
with an exploration rework (below). Mental model: **act · you · make&trade**.

### Main hub — 6 buttons
`⛏️ Mine` · `🌲 Harvest` · `🗺️ Explore` · `🧍 Character` · `🧰 Gear` · `🔨 Workshop`

(Down from 16. Descend/Ascend, Inventory, Stats, Build, Workshop, Market, Vault, Recipes,
Skills, Forge all move into a sub-hub or into the Mine grid — see below.)

### Character hub — "everything about you" (owner-confirmed)
`🧍 Overview` (stat card) · `📦 Inventory` · `📊 Stats` · `🌳 Skills` · `🏦 Vault`

### Workshop hub — "make, repair & trade"
`🔨 Craft` · `🛠️ Repair` · `🔥 Forge` · `🛒 Market`

- **Craft consolidates Build + Craft + Recipes** into one entry (owner: "3 functions … that
  all do basically the same thing … consolidate into one"). They already share
  `mining_workflow.craft`; the recipe browser is the richer surface and subsumes the Build
  modal. Repair = the old Workshop repair flow; Forge = #905 gate; Market = buy/sell.

### Explore hub — open-world (NEW direction, stub for now)
A **separate open-world explorer**, **not tied to mine depth**: `🎣 Fishing` · `🧭 Roam` ·
`📜 Quests` · (more). **Exact commands undefined** (owner: "haven't been defined yet"). Ships
as a stub/"early" hub; fleshed out in its own design pass.

### Mine — 3D grid navigator (NEW world model, needs sign-off before build)
The Mine action gains **6 movement buttons** so the player roams and discovers a grid freely;
this **replaces** the old linear Descend/Ascend.

- Movement: `⬆️ North` · `⬇️ South` · `⬅️ West` · `➡️ East` · `🔼 Up` · `🔽 Down` + `⛏️ Mine here`.
  **Refined post-build (owner, in-chat 2026-06-22): mining IS movement** — there is no separate
  move vs. Mine-here; each *directional dig* moves you one cell into it and mines it (dig down →
  descend a cell, dig north → tunnel north). The six buttons are directional digs; "Mine here" is
  dropped. Shipped that way in the PR-3 follow-up below.
- **Proposed v1 (awaiting owner confirm):** a finite grid per depth level — N/S/E/W roam the
  current level (each cell rolls its own resource odds + occasional event/treasure, revealed on
  visit = light fog-of-war); Up/Down change depth (old `0–3` becomes the z-axis, still gated by
  light, deeper = richer); `Mine here` digs the current cell.
- **Open design questions — ALL RESOLVED (owner, Q-0173, question panel, 2026-06-19):** see the
  four DECIDED bullets below.
- **World model — DECIDED (owner, Q-0173, 2026-06-17):** a **seed-deterministic procedural grid we
  generate ourselves** — any number ("seed") feeds our own generator, so `seed 12345` gives everyone
  the same world (deterministic · **shareable** · effectively infinite). This resolves "fixed vs
  procedural/infinite" above → **procedural.** NOT literal Minecraft terrain (no API fetches it;
  replicating it needs Cubiomes for biomes — a *later* upgrade — or a Java generator, rejected as too
  heavy for Railway).
- **Grid scope — DECIDED (owner, Q-0173, 2026-06-19): ONE shared grid** per seed (same world for
  everyone, shareable) — not per-level, not per-player.
- **Depth mapping — DECIDED (owner, Q-0173, 2026-06-19): the vertical axis = the existing depth bands.**
  Down a row = today's deeper/richer band, so the tuned `utils/mining/world.py` ore tables/balance and
  the "descend" metaphor carry over unchanged; horizontal (N/S/E/W) = lateral variety within a band;
  each cell's exact yield stays seed-determined. (This supersedes the "Proposed v1" each-cell-rolls-its-
  own-band sketch above.)
- **Movement / encounters — DECIDED (owner, Q-0173, 2026-06-19): v1 = free movement, NO encounters**
  (smallest surface, no new balance system). **Encounters ARE wanted, as a separate later session** —
  the owner's shape: **depth-gated, sparse** random encounters ("after a certain depth you can get
  random encounters, but not too many"). Build PR 3 encounter-free; capture encounters as their own
  follow-up plan.

## Build order

1. **PR 1 — in-place image cards** ✅ (PR #911) — inventory/gear cards stop stacking as
   ephemerals (independent; already green).
2. **PR 2 — hub declutter** ✅ **SHIPPED (2026-06-19, PR #1131)**: main hub → the 6 (⛏️ Mine ·
   🌲 Harvest · 🗺️ Explore · 🧍 Character · 🧰 Gear · 🔨 Workshop); new **Character** sub-hub
   (`views/mining/character_hub.py` — Overview/Inventory/Stats/Skills/Vault/**Home**) + the
   **Workshop** sub-hub (shipped earlier) + **Explore** open-world *stub* sub-hub
   (`views/mining/explore_hub.py` — Fishing/Roam/Quests "coming soon"). Descend/Ascend AND the
   old depth-tied mining random-event explore folded into the Mine action (`MineView`) as an
   interim until PR 3. **Deviations (owner review):** (a) **Home** placed in the Character
   sub-hub (it personalizes the Character card; the plan list predated #910); (b) the main hub's
   new 🗺️ Explore (open-world stub, `custom_id mining:explore_hub`) is a *different concept*
   from the depth-event explore that folded into Mine — routing documented in PR #1131.
3. **PR 3 — grid Mine** ✅ **SHIPPED (#1281, 2026-06-22)**: the (x,y,z) seed-deterministic world +
   fog-of-war discovery. Pure `utils/mining/grid.py` (`cell_at` + map render); migration 085
   (`pos_x`/`pos_y` on `mining_player_state` [z = the existing `depth`] + `mining_world` per-guild
   seed + `mining_discovered` fog of war); `utils/db/games/mining_grid.py` on the RS02 boundary
   ratchet; `views/mining/grid_mine_view.py` (`MineGridView`) replacing the interim linear
   `MineView`; `!mine` opens it + `!mineworld` shows/reseeds the shared seed. **v1 is
   encounter-free** (owner: encounters are a separate later session — captured below).
   - **PR 3 follow-up — dig IS movement** ✅ **SHIPPED (2026-06-22, owner correction)**: replaced the
     separate move + `Mine here` with one `mining_workflow.dig(direction)` — each directional dig moves
     you into the adjacent cell **and** mines it (the navigator is six directional dig buttons, no
     Mine-here). Atomic move + loot + fog-mark + wear + the down-dig depth-record bonus.
4. **Later — encounters** (owner-wanted, own session): depth-gated, *sparse* random encounters
   on top of the grid (the owner's shape — "after a certain depth you can get random
   encounters, but not too many"). Captured in
   [`../ideas/mining-grid-encounters-2026-06-22.md`](../ideas/mining-grid-encounters-2026-06-22.md).
   **✅ Design decided (owner, Q-0198, 2026-06-28):** build **loot/flavour-only first**; combat is a
   fast-follow reusing the creature/deathmatch engine. The runtime session is now startable.
5. **Later — open-world Explore**: fishing / quests / roam — own design pass (the main-hub
   🗺️ Explore now forwards to the federated world hub).

## Source anchors

- Hub + sub-hubs: `disbot/views/mining/main_panel.py` (the `MiningHubView` PersistentView) +
  `gear_panel.py` · `market_panel.py` · `vault_panel.py` · `skills_panel.py` · `forge_panel.py`
  · `workshop_panel.py` · `recipe_browser.py` · `character_panel.py`.
- World model (for the grid): `disbot/utils/mining/world.py` (currently linear depth).
- All mining writes go through `disbot/services/mining_workflow.py` (RS02 boundary) — the grid
  movement must too.
- Folio: `docs/subsystems/games.md`; lane plan:
  `docs/planning/mining-structures-skill-tree-plan-2026-06-14.md`.

## Mockups

Rendered comparison images (Option A/B/C + the revised Option A with grid Mine + open-world
Explore) were shared in the live session; the renderer is throwaway (`/tmp/mockups/`). Re-render
from the IA above if needed.

## Design standard this produced

The Category → Type → Variant browser and the hub → sub-hub → panel tree are two instances of one
pattern. It is codified as the **3-layer menu doctrine** (owner directive, 2026-06-15) in
[`../building-roadmap/hub-ui-standard.md`](../building-roadmap/hub-ui-standard.md)
§ "The 3-layer menu doctrine (navigation depth)" — the standard for **any** new menu in the bot:
divide a crowded surface into ≤3 small levels (Category → Type → Variant), each an in-place
`HubView` page with per-level back nav, never a flat list or pagination.
