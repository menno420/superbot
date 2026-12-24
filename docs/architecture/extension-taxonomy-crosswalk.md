# Extension-type taxonomy crosswalk

> **Status:** `living-ledger` — **GENERATED — NOT SOURCE OF TRUTH.** Do not edit by hand.
> Regenerate with `python3.10 scripts/extension_crosswalk.py --write` after editing
> `architecture_rules/extension_roles.yaml`. Sources: `disbot/config.py` (`INITIAL_EXTENSIONS`),
> `disbot/utils/subsystem_registry.py` (`SUBSYSTEMS`), and that overlay. `--check` guards staleness.

_Generator:_ `scripts/extension_crosswalk.py` `v1`  ·  **64** extensions  ·  **48** registered subsystems  ·  **16** non-1:1 extensions.

Every loaded extension classified by **role** (editorial — in `architecture_rules/extension_roles.yaml`) and joined to the registry. A ✓ in *Registered* means the extension is a 1:1 subsystem identity; the non-1:1 rows are surfaces/maintenance/adapters that **back** a subsystem or the platform.

## Roles

| Role | Count | Meaning |
|---|---:|---|
| `bootstrap` | 3 | Load-order / lifecycle-critical admission or setup; sensitive to INITIAL_EXTENSIONS ordering. |
| `hub` | 3 | A routing/composition layer that surfaces other subsystems; owns little or no domain state of its own. |
| `lab` | 1 | A development / UX laboratory surface; not a production product surface. |
| `maintenance` | 3 | A background-loop cog (scheduled work) with no subsystem identity; runtime/ops, not a product surface. |
| `operational_adapter` | 2 | A bridge to a control plane or external operation (not an in-guild product feature). |
| `product_subsystem` | 40 | A feature vertical with its own owner, views, and tests. |
| `shared_platform` | 7 | A broad cross-cutting capability with high blast radius (admin, settings, AI, diagnostics, help, utility). |
| `specialized_surface` | 5 | One of several surfaces within a single domain vertical (e.g. the BTD6 sub-cogs) — backs a registered subsystem rather than being its own. |

## Crosswalk (load order)

| # | Extension | Role | Registered | Backs | Note |
|---:|---|---|:--:|---|---|
| 1 | `bootstrap_access` | `bootstrap` | — |  | Installs the prefix+slash command-access guard; MUST load first. Platform admission, not a product subsystem. |
| 2 | `admin` | `shared_platform` | ✓ |  | Cog management, server stats, diagnostics entry; administrator floor. |
| 3 | `help` | `shared_platform` | ✓ |  | Help catalogue/projection surface; every subsystem's Help route composes it. |
| 4 | `role` | `product_subsystem` | ✓ |  |  |
| 5 | `role_grants` | `maintenance` | — | `role` | Temporary-role expiry sweep loop (+ the !temprole grant command); no subsystem identity — backs the role product. |
| 6 | `starboard` | `product_subsystem` | — |  | Starboard / Hall-of-Fame (idea B1) — N ⭐-reactions immortalize a message in a configured channel; reuses the raw-reaction seam. |
| 7 | `moderation` | `product_subsystem` | ✓ |  |  |
| 8 | `automod` | `product_subsystem` | ✓ |  | Automod rules engine (Q-0108). |
| 9 | `image_moderation` | `product_subsystem` | ✓ |  | Image moderation — OpenAI omni-moderation filter (Q-0108). |
| 10 | `xp` | `product_subsystem` | ✓ |  |  |
| 11 | `karma` | `product_subsystem` | ✓ |  | Peer reputation (thanks/upvote); audited karma_service seam + leaderboard. |
| 12 | `uwulock` | `product_subsystem` | ✓ |  | Timed uwu speech lock — webhook relay of a locked member's messages; audited uwulock_service seam. |
| 13 | `swearjar` | `product_subsystem` | ✓ |  | Swear jar — counts members' swearing per server (counts only, optional coin fine); swearjar_service seam. |
| 14 | `blackjack` | `product_subsystem` | ✓ |  | Game. |
| 15 | `casino` | `product_subsystem` | ✓ |  | Game (multiplayer poker / casino table). |
| 16 | `rps_tournament` | `product_subsystem` | ✓ |  | Game (tournament orchestration). |
| 17 | `utility` | `shared_platform` | ✓ |  | General utility commands. |
| 18 | `cleanup` | `product_subsystem` | ✓ |  | Message-cleanup policy. |
| 19 | `channel` | `product_subsystem` | ✓ |  | Channel management (server-management area). |
| 20 | `inventory` | `product_subsystem` | ✓ |  |  |
| 21 | `economy` | `product_subsystem` | ✓ |  |  |
| 22 | `treasury` | `product_subsystem` | ✓ |  | Server-owned coin pool — the economy↔governance seam (contribute / manager-disburse). |
| 23 | `counting` | `product_subsystem` | ✓ |  | Counting game. |
| 24 | `deathmatch` | `product_subsystem` | ✓ |  | Game (1v1 duels). |
| 25 | `proof_channel` | `product_subsystem` | ✓ |  |  |
| 26 | `event_signup` | `product_subsystem` | ✓ |  | Event sign-ups — answer buttons, live counts, Bloons Social Season forecast; event_signup_service seam. |
| 27 | `quiz` | `product_subsystem` | ✓ |  | Quizzes — one engine for every topic; solo, duel and group play; quiz_service seam. |
| 28 | `adventure` | `product_subsystem` | ✓ |  | Adventures — stories as data, one rules core, turns stored so they survive a restart; adventure_service seam. |
| 29 | `mining` | `product_subsystem` | ✓ |  | Mining character platform (large vertical). |
| 30 | `mining_relay` | `operational_adapter` | — | `mining` | Bot-to-web mineverse READ-relay push loop (mining snapshot v1 contract); dormant unless the relay env vars are set. |
| 31 | `fishing` | `product_subsystem` | ✓ |  | Fishing minigame (ecosystem |
| 32 | `creature` | `product_subsystem` | ✓ |  | Creature catch/collection game v1 (catch slice; level-normalized PvP later). |
| 33 | `creature_battle` | `product_subsystem` | — |  | Creature PvP battle cog (!cbattle) — part of the Creatures subsystem (not a separate registered subsystem; surfaced via creature_cog's Help hook). |
| 34 | `farm` | `product_subsystem` | ✓ |  | Idle egg/chicken farm — the bot's first idle (accrue-over-time) game. |
| 35 | `diagnostic` | `shared_platform` | ✓ |  | `!platform` diagnostics; broad cross-subsystem read-model surface. |
| 36 | `health_maintenance` | `maintenance` | — | `diagnostic` | Scheduled health-findings retention loop; no subsystem identity. |
| 37 | `ai` | `shared_platform` | ✓ |  | AI orchestration / answerability; cross-cutting. |
| 38 | `ai_review` | `shared_platform` | — |  | AI answer review log (didn't-know outcomes + user corrections); cross-cutting observability surface, no subsystem identity. |
| 39 | `media_maintenance` | `maintenance` | — |  | Scheduled media/YouTube cache purge loop; no subsystem identity. |
| 40 | `btd6` | `product_subsystem` | ✓ |  | BTD6 core data / answerability vertical. |
| 41 | `btd6_reference` | `specialized_surface` | — | `btd6` | BTD6 reference lookups. |
| 42 | `btd6_events` | `specialized_surface` | — | `btd6` | BTD6 live-events surface. |
| 43 | `btd6_strategy` | `specialized_surface` | — | `btd6` |  |
| 44 | `paragon` | `specialized_surface` | — | `btd6` | BTD6 paragon grounding surface. |
| 45 | `project_moon` | `product_subsystem` | ✓ |  | Project Moon (Limbus) knowledge domain — read-only structural/lore reference; own data/identity (Q-0192). AI grounding path is a later PR. |
| 46 | `btd6_ops` | `specialized_surface` | — | `btd6` | BTD6 data-ops (seed/refresh); operational flavor within the BTD6 vertical. |
| 47 | `chain` | `product_subsystem` | ✓ |  | Command-chain subsystem. |
| 48 | `general` | `product_subsystem` | ✓ |  | General-content commands. |
| 49 | `four_twenty` | `product_subsystem` | ✓ |  | Novelty / community feature. |
| 50 | `leaderboard` | `product_subsystem` | ✓ |  | Cross-subsystem leaderboards (reads XP/games). |
| 51 | `settings` | `shared_platform` | ✓ |  | Settings hub; cross-cutting config surface. |
| 52 | `logging` | `product_subsystem` | ✓ |  | Server-logging subsystem. |
| 53 | `games` | `hub` | ✓ |  | Games hub (routes blackjack/deathmatch/counting/rps). |
| 54 | `community` | `hub` | ✓ |  | Community hub. |
| 55 | `community_spotlight` | `product_subsystem` | ✓ |  | Community Spotlight (community-hub child; registered subsystem). |
| 56 | `welcome` | `product_subsystem` | ✓ |  | Welcome service (join embeds + optional PIL cards). |
| 57 | `counters` | `product_subsystem` | ✓ |  | Dynamic server counters. |
| 58 | `ticket` | `product_subsystem` | ✓ |  | Support tickets — private channels, claim/close/transcript; opens by command, panel, or AI. |
| 59 | `security` | `product_subsystem` | ✓ |  | Security tiers 1+2 — raid detection + account-age filter (Q-0111). |
| 60 | `setup` | `bootstrap` | — | `server_management` | Advanced setup wizard (!setupadvanced / /setup-advanced) + on-join launcher + /setup-* helpers; lifecycle-critical, load-order sensitive. |
| 61 | `quicksetup` | `bootstrap` | — | `server_management` | Essential Setup — the primary setup front door (!setup / /setup); thin command surface over views.setup.essential_setup (the plain-language spine). |
| 62 | `server_management` | `hub` | ✓ |  | Routing-only hub (moderation/channels/roles/cleanup/setup); holds no capability of its own. |
| 63 | `hermes` | `operational_adapter` | — |  | Bridge to the Hermes control plane / external operation. |
| 64 | `ux_lab` | `lab` | ✓ |  | Zero-write UX pattern gallery (admin-gated); design vocabulary, not a product surface. |

## Non-1:1 extensions (no registry identity)

These load as extensions but are **not** registered subsystems — they are classified by role instead of being product verticals:

- `bootstrap_access` (`bootstrap`) — Installs the prefix+slash command-access guard; MUST load first. Platform admission, not a product subsystem.
- `role_grants` (`maintenance` → backs `role`) — Temporary-role expiry sweep loop (+ the !temprole grant command); no subsystem identity — backs the role product.
- `starboard` (`product_subsystem`) — Starboard / Hall-of-Fame (idea B1) — N ⭐-reactions immortalize a message in a configured channel; reuses the raw-reaction seam.
- `mining_relay` (`operational_adapter` → backs `mining`) — Bot-to-web mineverse READ-relay push loop (mining snapshot v1 contract); dormant unless the relay env vars are set.
- `creature_battle` (`product_subsystem`) — Creature PvP battle cog (!cbattle) — part of the Creatures subsystem (not a separate registered subsystem; surfaced via creature_cog's Help hook).
- `health_maintenance` (`maintenance` → backs `diagnostic`) — Scheduled health-findings retention loop; no subsystem identity.
- `ai_review` (`shared_platform`) — AI answer review log (didn't-know outcomes + user corrections); cross-cutting observability surface, no subsystem identity.
- `media_maintenance` (`maintenance`) — Scheduled media/YouTube cache purge loop; no subsystem identity.
- `btd6_reference` (`specialized_surface` → backs `btd6`) — BTD6 reference lookups.
- `btd6_events` (`specialized_surface` → backs `btd6`) — BTD6 live-events surface.
- `btd6_strategy` (`specialized_surface` → backs `btd6`)
- `paragon` (`specialized_surface` → backs `btd6`) — BTD6 paragon grounding surface.
- `btd6_ops` (`specialized_surface` → backs `btd6`) — BTD6 data-ops (seed/refresh); operational flavor within the BTD6 vertical.
- `setup` (`bootstrap` → backs `server_management`) — Advanced setup wizard (!setupadvanced / /setup-advanced) + on-join launcher + /setup-* helpers; lifecycle-critical, load-order sensitive.
- `quicksetup` (`bootstrap` → backs `server_management`) — Essential Setup — the primary setup front door (!setup / /setup); thin command surface over views.setup.essential_setup (the plain-language spine).
- `hermes` (`operational_adapter`) — Bridge to the Hermes control plane / external operation.
