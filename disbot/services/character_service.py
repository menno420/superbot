"""A player's character: who they are, what they learned, what that is worth.

The only writer of ``player_characters`` and ``player_stats``. Game XP is the one
way to train (``game_xp_service.award`` calls :func:`train` in its transaction), so
the daily limit per game holds for stats too.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import TYPE_CHECKING

from core.events import bus
from services import economy_service
from services.fights.duel import Duelist
from services.fights.moves import SPECIALS
from utils import db, skill_trees
from utils.characters import (
    CHARACTERS,
    MAGIC,
    TRAINS,
    WANDERER,
    Character,
    StatLevel,
    character_of,
    gains,
    level_bonus,
    spell_bonus,
    stat_levels,
)
from utils.equipment import EffectiveStats, compute_stats
from utils.skill_trees import skill_stats

if TYPE_CHECKING:
    import asyncpg

CHANGE_COST = 500
CHANGE_REASON = "character:change"
_OLD_SCREEN = "You changed character since this screen opened. Look at the price again."


@dataclass(frozen=True)
class Sheet:
    """Everything a screen shows about a member's character."""

    character: Character
    stats: tuple[StatLevel, ...]
    changes: int  # how often they chose; 0 is a Wanderer who never did

    @property
    def levels(self) -> dict[str, int]:
        return {s.stat.key: s.level for s in self.stats}

    @property
    def cost(self) -> int:
        """What becoming somebody else costs now."""
        return CHANGE_COST if self.changes else 0


async def sheet(
    guild_id: int,
    user_id: int,
    as_character: str | None = None,
    *,
    conn: asyncpg.Connection | None = None,
) -> Sheet:
    """This member's sheet, or what it would be *as_character*."""
    key, changes = await db.get_character(user_id, guild_id, conn=conn)
    character = character_of(as_character or key)
    points = await db.get_stat_points(user_id, guild_id, conn=conn)
    return Sheet(character, tuple(stat_levels(character, points)), changes)


async def stats_of(
    user_id: int,
    guild_id: int,
    as_character: str | None = None,
) -> EffectiveStats:
    """What this member is worth in a game: gear, skill points and stats."""
    gear = compute_stats(await db.get_equipment(str(user_id), guild_id))
    return gear + await extra_of(user_id, guild_id, as_character)


async def extra_of(
    user_id: int,
    guild_id: int,
    as_character: str | None = None,
) -> EffectiveStats:
    """The part of :func:`stats_of` that is not gear: skill points and stats."""
    points = skill_stats(await db.get_skills(user_id, guild_id))
    return points + level_bonus(
        (await sheet(guild_id, user_id, as_character)).levels,
    )


async def perks_of(
    guild_id: int,
    user_id: int,
    *,
    conn: asyncpg.Connection | None = None,
) -> dict[str, int]:
    """What this member's skills do, per effect."""
    return skill_trees.perks(await db.get_skills(user_id, guild_id, conn=conn))


async def moves_of(
    guild_id: int,
    user_id: int,
    *,
    conn: asyncpg.Connection | None = None,
) -> tuple[str, ...]:
    """The learned special moves this member takes into a fight."""
    taken = await db.get_taken_moves(user_id, guild_id, conn=conn)
    return tuple(key for key in taken if key in SPECIALS)


async def duelist(guild_id: int, user_id: int, name: str, *, own: bool) -> Duelist:
    """This member in a duel: as their character, with their *own* gear, stats and
    skills or with the same as everybody.
    """
    mine = await sheet(guild_id, user_id)
    who = Duelist(user_id, name, mine.character.key)
    if own:
        who.stats = await stats_of(user_id, guild_id)
        who.spell = spell_bonus(mine.levels[MAGIC])
        who.perks = await perks_of(guild_id, user_id)
        who.learned = await moves_of(guild_id, user_id)
    return who


async def train(
    guild_id: int,
    user_id: int,
    action: str,
    amount: int,
    *,
    trains: Mapping[str, float] | None = None,
    conn: asyncpg.Connection | None = None,
) -> dict[str, int]:
    """Let *amount* game XP from *action* train the stats that belong to it."""
    shares = TRAINS.get(action, {}) if trains is None else trains
    if not shares:
        return {}
    key, _ = await db.get_character(user_id, guild_id, conn=conn)
    gained = gains(character_of(key), shares, amount)
    faster = skill_trees.LEARNS.get(action)
    if faster:
        percent = (await perks_of(guild_id, user_id, conn=conn)).get(faster, 0)
        gained = {s: points * (100 + percent) // 100 for s, points in gained.items()}
    if gained:
        await db.add_stat_points(user_id, guild_id, gained, conn=conn)
    return gained


@dataclass(frozen=True)
class Choice:
    ok: bool
    message: str


async def choose(guild_id: int, user_id: int, key: str, *, seen: int) -> Choice:
    """Become *key*. The first choice is free, and your stats always stay.

    Skills stay too, unless the new character has too few levels to pay for them:
    then all points come back.

    *seen* is ``Sheet.changes`` when the price was shown: an old screen that says
    "free" must never charge.
    """
    if key not in CHARACTERS:
        return Choice(False, "That character does not exist.")
    new = CHARACTERS[key]
    current, changes = await db.get_character(user_id, guild_id)
    if (current or WANDERER) == key:
        return Choice(False, f"You are the {new.label} already.")
    if changes != seen:
        return Choice(False, _OLD_SCREEN)
    cost = CHANGE_COST if changes else 0
    balance: int | None = None
    forgot = False
    try:
        async with db.transaction() as conn:
            # First, like everything that touches skills and coins together.
            await db.lock_skills(user_id, guild_id, conn=conn)
            if cost:
                balance = await economy_service.debit_in_txn(
                    conn,
                    guild_id,
                    user_id,
                    cost,
                    reason=CHANGE_REASON,
                    actor_id=user_id,
                )
            if not await db.set_character(
                user_id,
                guild_id,
                key,
                changes=changes,
                conn=conn,
            ):
                raise _ChosenMeanwhileError
            forgot = await _forget_what_is_too_much(guild_id, user_id, conn)
    except economy_service.InsufficientFundsError:
        return Choice(
            False, f"Changing character costs **{cost}** 🪙, and you have fewer."
        )
    except _ChosenMeanwhileError:
        return Choice(False, _OLD_SCREEN)
    if cost:
        await bus.emit(
            economy_service.EVT_BALANCE_CHANGED,
            guild_id=guild_id,
            user_id=user_id,
            delta=-cost,
            new_balance=balance,
            reason=CHANGE_REASON,
        )
    text = f"You are the **{new.label}** now."
    if forgot:
        text += " Your skill points came back: spend them again under **Skills**."
    return Choice(True, text)


async def _forget_what_is_too_much(
    guild_id: int,
    user_id: int,
    conn: asyncpg.Connection,
) -> bool:
    """A head start pays for skills only as long as you have it."""
    ranks = await db.get_skills(user_id, guild_id, conn=conn)
    if not ranks:
        return False
    now = await sheet(guild_id, user_id, conn=conn)
    level = db.level_progress(await db.get_total_xp(user_id, guild_id, conn=conn))[0]
    if skill_trees.Points(now.levels, level, ranks).is_paid:
        return False
    await db.forget_skills(user_id, guild_id, list(ranks), conn=conn)
    return True


class _ChosenMeanwhileError(Exception):
    """Two presses at once: the second one must not pay."""


__all__ = [
    "CHANGE_COST",
    "Choice",
    "Sheet",
    "choose",
    "duelist",
    "extra_of",
    "moves_of",
    "perks_of",
    "sheet",
    "stats_of",
    "train",
]
