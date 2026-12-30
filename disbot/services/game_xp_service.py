"""Game-XP service — the shared cross-game progression track (§7.4).

The second XP track the owner taste table (brainstorm §7.2) calls for:
**chat XP** keeps driving the auto-role tiers untouched; **game XP** is a
separate, guild-scoped track shared by *all* game cogs, whose function is
**prestige + leaderboard** (and, later, capped skill points) — never
content gates.

Mirrors :mod:`services.xp_service`: this service is the only path through
which production code grants game XP, so every grant goes through one
central award policy (XP ≈ effort/risk; money moves award nothing, so
sell/buy can't farm it) and emits the catalogued events.

Central award policy (v1 — tunable constants, not per-game code):

==============  ======================  =====================================
action          XP                      attribution
==============  ======================  =====================================
mine            3 + depth               ``GAME_MINING``
harvest         2                       ``GAME_MINING``
explore         4 + depth               ``GAME_MINING``
depth_record    25 (one-time per band)  ``GAME_MINING``
craft           8                       ``GAME_CRAFTING``
quick_craft     8                       ``GAME_CRAFTING``
repair          3                       ``GAME_CRAFTING``
fish            5                       ``GAME_FISHING``
collect_eggs    3                       ``GAME_FARM``
catch           4                       ``GAME_CREATURE``
battle_win      6                       ``GAME_CREATURE`` (PvP is normalized)
quiz            1 + right answers       ``GAME_QUIZ`` (from 3 right answers)
duel            3 (6 for the winner)    ``GAME_DUEL`` (between members)
adventure_roll  5                       ``GAME_ADVENTURE``
adventure_move  2                       ``GAME_ADVENTURE`` (in a fight)
sell / buy      0                       (money moves never award XP)
==============  ======================  =====================================

**Daily soft cap** (per game, per UTC day): the first
:data:`DAILY_SOFT_CAP` XP award at full rate; beyond it awards are scaled
by :data:`CAPPED_RATE` (floor 1 — soft, never zero), so no single game is
the optimal infinite farm.  The day counter is read-compute-write inside
the caller's transaction under the same member lock as the shared level.
Multi-player transactions must award in ascending user ID order.

**Levels are shared and derived**: ``level = level_progress(SUM(xp))``
using the existing chat-XP curve (``5·lvl² + 50·lvl + 100``) — one curve
bot-wide, no second formula, no stored level column.

Transaction contract (Q-0071): :func:`award` takes the workflow's open
``conn`` so the XP write commits atomically with the action that earned
it; the **caller emits the events after commit** via
:func:`emit_award_events` (the ``economy_service.transfer`` precedent).
"""

from __future__ import annotations

import logging
from collections.abc import Mapping
from contextlib import nullcontext
from dataclasses import dataclass
from typing import TYPE_CHECKING

from core.events import bus
from core.runtime import usage
from services import character_service, score_service
from utils import db

if TYPE_CHECKING:
    import asyncpg

logger = logging.getLogger("bot.game_xp_service")

# Event names — also listed in core/events_catalogue.KNOWN_EVENTS.
EVT_GAME_XP_AWARDED = "game_xp.awarded"
EVT_GAME_LEVEL_UP = "game_xp.level_up"

# Game identifiers (the `game` column). New games add a constant here and
# call award() — no schema or service change needed.
GAME_MINING = "mining"
GAME_CRAFTING = "crafting"
GAME_FISHING = "fishing"
GAME_CREATURE = "creature"
GAME_FARM = "farm"
GAME_QUIZ = "quiz"
GAME_DUEL = "duel"
GAME_ADVENTURE = "adventure"

# Display metadata for the cross-game read surfaces (the world card, leaderboards).
# (emoji, label) per game key; an unknown key falls back to a titled key (so a new
# game still renders honestly before it is listed here). The world card reads this.
GAME_LABELS: dict[str, tuple[str, str]] = {
    GAME_MINING: ("⛏️", "Mining"),
    GAME_CRAFTING: ("🔨", "Crafting"),
    GAME_FISHING: ("🎣", "Fishing"),
    GAME_CREATURE: ("🐾", "Creatures"),
    GAME_FARM: ("🐔", "Farm"),
    GAME_QUIZ: ("🧠", "Quiz"),
    GAME_DUEL: ("⚔️", "Duels"),
    GAME_ADVENTURE: ("🗺️", "Adventures"),
}


def game_display(game: str) -> tuple[str, str]:
    """``(emoji, label)`` for a game key — falls back to a titled key."""
    return GAME_LABELS.get(game, ("🎮", game.replace("_", " ").title()))


# Per-game, per-UTC-day full-rate budget; beyond it, awards scale by
# CAPPED_RATE (floor 1). One constant to retune or disable (set to 0 to
# cap nothing... set very high to disable the cap).
DAILY_SOFT_CAP = 400
CAPPED_RATE = 0.25

# The central award table — action name → base XP (depth-scaled actions
# add the player's current band).
_AWARDS: dict[str, int] = {
    "mine": 3,
    "harvest": 2,
    "explore": 4,
    "fish": 5,
    "collect_eggs": 3,
    "catch": 4,
    "battle_win": 6,
    "depth_record": 25,
    "craft": 8,
    "quick_craft": 8,
    "repair": 3,
    "quiz": 1,
    "duel": 3,
    "duel_win": 6,
    "adventure_roll": 5,
    "adventure_move": 2,
}
_DEPTH_SCALED = {"mine", "explore", "quiz"}  # quiz: depth = right answers


@dataclass(frozen=True)
class GameXpAward:
    """Result of one award — carries everything the caller needs to render
    an inline note and to emit the post-commit events.
    """

    guild_id: int
    user_id: int
    game: str
    action: str
    amount: int
    game_total: int
    shared_total: int
    level: int
    leveled_up: bool

    @property
    def note(self) -> str:
        """The inline level-up notice (render only when ``leveled_up``)."""
        return f"🎉 Game level up — you reached **Level {self.level}**!"


def xp_for_action(action: str, *, depth: int = 0) -> int:
    """The award table, pure: base XP (+ depth for depth-scaled actions)."""
    base = _AWARDS.get(action, 0)
    if base and action in _DEPTH_SCALED:
        return base + max(0, depth)
    return base


async def award(
    guild_id: int,
    user_id: int,
    *,
    game: str,
    action: str,
    depth: int = 0,
    trains: Mapping[str, float] | None = None,
    conn: asyncpg.Connection | None = None,
) -> GameXpAward | None:
    """Grant the action's XP; return the award, or None for 0-XP actions.

    The XP also trains the character's stats: those of the action
    (``utils.characters.TRAINS``), or *trains* when only the caller knows.

    Pass the owning workflow's *conn* so the grant commits atomically with
    the action that earned it. A standalone grant owns its transaction,
    including the score and training. **No events are emitted here** — call
    :func:`emit_award_events` after the transaction commits.
    """
    amount = xp_for_action(action, depth=depth)
    if amount <= 0:
        return None
    async with db.transaction() if conn is None else nullcontext(conn) as tx:
        await db.lock_game_xp(user_id, guild_id, conn=tx)
        today = score_service.score_day()
        row = await db.get_game_xp_row(user_id, guild_id, game, conn=tx)
        day_xp_today = row["day_xp"] if row["day"] == today else 0
        if day_xp_today >= DAILY_SOFT_CAP:
            amount = max(1, int(amount * CAPPED_RATE))
        shared_before = await db.get_total_xp(user_id, guild_id, conn=tx)
        game_total = await db.add_game_xp(
            user_id,
            guild_id,
            game,
            amount,
            day=today,
            conn=tx,
        )
        await score_service.add(
            guild_id,
            user_id,
            score_service.GAME_XP,
            amount,
            detail=game,
            day=today,
            conn=tx,
        )
        await character_service.train(
            guild_id,
            user_id,
            action,
            amount,
            trains=trains,
            conn=tx,
        )
    shared_after = shared_before + amount
    level_before, _, _ = db.level_progress(shared_before)
    level_after, _, _ = db.level_progress(shared_after)
    return GameXpAward(
        guild_id=guild_id,
        user_id=user_id,
        game=game,
        action=action,
        amount=amount,
        game_total=game_total,
        shared_total=shared_after,
        level=level_after,
        leveled_up=level_after > level_before,
    )


async def emit_award_events(award_result: GameXpAward) -> None:
    """Emit the catalogued events for one award — AFTER the owning
    transaction has committed (never inside it).
    """
    game = award_result.game if award_result.game in GAME_LABELS else "other"
    usage.committed(award_result.guild_id, f"game.xp.{game}")
    await bus.emit(
        EVT_GAME_XP_AWARDED,
        guild_id=award_result.guild_id,
        user_id=award_result.user_id,
        game=award_result.game,
        action=award_result.action,
        amount=award_result.amount,
        total=award_result.shared_total,
    )
    if award_result.leveled_up:
        await bus.emit(
            EVT_GAME_LEVEL_UP,
            guild_id=award_result.guild_id,
            user_id=award_result.user_id,
            level=award_result.level,
            total=award_result.shared_total,
        )


async def level_info(guild_id: int, user_id: int) -> tuple[int, int, int]:
    """``(level, into_level, needed_for_next)`` from the shared total."""
    total = await db.get_total_xp(user_id, guild_id)
    return db.level_progress(total)


@dataclass(frozen=True)
class GameStanding:
    """One game's slice of a player's cross-game identity (read-only)."""

    game: str
    level: int
    xp: int

    @property
    def emoji(self) -> str:
        return game_display(self.game)[0]

    @property
    def label(self) -> str:
        return game_display(self.game)[1]


@dataclass(frozen=True)
class WorldIdentity:
    """A player's federated cross-game identity (Explore-hub PR 3, read-only).

    The **global** pool is the shared progression total (``SUM(xp)`` across every
    game) and its derived level; **per-game** standings are each game's own XP run
    through the same level curve — so one card characterizes a player across the
    whole open world without a second progression model. Pure read aggregation
    over the existing ``game_xp`` table — there is no new schema and no write.
    """

    global_level: int
    global_into: int
    global_needed: int
    global_total: int
    #: Per-game standings, highest-XP first (deterministic; ties break on game key).
    per_game: tuple[GameStanding, ...]

    @property
    def has_progress(self) -> bool:
        return self.global_total > 0


async def world_identity(guild_id: int, user_id: int) -> WorldIdentity:
    """The player's cross-game identity — global level + each game's standing.

    Reads the per-game ``game_xp`` rows once and derives every level from the
    one shared curve (``db.level_progress``): the global level from the summed
    total, each game's level from its own XP. Read-only; no events, no writes.
    """
    totals = await db.get_game_xp(user_id, guild_id)
    shared_total = sum(totals.values())
    g_level, g_into, g_needed = db.level_progress(shared_total)
    per_game = tuple(
        GameStanding(game=game, level=db.level_progress(xp)[0], xp=xp)
        # Highest XP first; the game key breaks ties so the order is deterministic.
        for game, xp in sorted(totals.items(), key=lambda kv: (-kv[1], kv[0]))
    )
    return WorldIdentity(
        global_level=g_level,
        global_into=g_into,
        global_needed=g_needed,
        global_total=shared_total,
        per_game=per_game,
    )


__all__ = [
    "EVT_GAME_XP_AWARDED",
    "EVT_GAME_LEVEL_UP",
    "GAME_MINING",
    "GAME_CRAFTING",
    "GAME_FISHING",
    "GAME_CREATURE",
    "GAME_FARM",
    "GAME_QUIZ",
    "GAME_DUEL",
    "GAME_ADVENTURE",
    "GAME_LABELS",
    "DAILY_SOFT_CAP",
    "CAPPED_RATE",
    "GameXpAward",
    "GameStanding",
    "WorldIdentity",
    "game_display",
    "xp_for_action",
    "award",
    "emit_award_events",
    "level_info",
    "world_identity",
]
