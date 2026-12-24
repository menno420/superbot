"""Learning skills: the write boundary for ``learned_skills``.

What there is to learn, and what it costs, is :mod:`utils.skill_trees`. Points are
never stored: they are the levels somebody has, minus what they learned. Every
change locks the member's skills first, so two presses at once can't spend the same
point.
"""

from __future__ import annotations

from collections.abc import Collection
from dataclasses import dataclass
from typing import TYPE_CHECKING

from core.events import bus
from services import character_service, economy_service
from utils import db
from utils.skill_trees import SKILLS, TAKE_ALONG, TREES, Points

if TYPE_CHECKING:
    import asyncpg

RESPEC_REASON = "mining:skill_respec"
RESPEC_TREE_REASON = "mining:skill_respec_branch"

# A base and something per game level; one tree is cheaper than all of them.
_ALL_COST = (200, 50)
_TREE_COST = (75, 25)


@dataclass(frozen=True)
class SkillResult:
    ok: bool
    message: str


@dataclass(frozen=True)
class Known:
    """Everything a screen shows about a member's skills."""

    points: Points
    moves: tuple[str, ...]  # the learned ones they take along
    character: str

    @property
    def ranks(self) -> dict[str, int]:
        return dict(self.points.ranks)

    @property
    def learned_moves(self) -> list[str]:
        return [k for k, s in SKILLS.items() if s.is_move and self.ranks.get(k)]


def respec_cost(level: int, *, one_tree: bool = False) -> int:
    base, per_level = _TREE_COST if one_tree else _ALL_COST
    return base + per_level * max(0, level)


async def known(
    guild_id: int,
    user_id: int,
    *,
    conn: asyncpg.Connection | None = None,
) -> Known:
    sheet = await character_service.sheet(guild_id, user_id, conn=conn)
    ranks = await db.get_skills(user_id, guild_id, conn=conn)
    return Known(
        Points(sheet.levels, await _game_level(guild_id, user_id, conn), ranks),
        await character_service.moves_of(guild_id, user_id, conn=conn),
        sheet.character.key,
    )


async def _game_level(
    guild_id: int,
    user_id: int,
    conn: asyncpg.Connection | None = None,
) -> int:
    xp = await db.get_total_xp(user_id, guild_id, conn=conn)
    return db.level_progress(xp)[0]


async def available_points(guild_id: int, user_id: int) -> int:
    """The points this member can spend now."""
    return (await known(guild_id, user_id)).points.total


async def learn(guild_id: int, user_id: int, key: str) -> SkillResult:
    """Spend one point on a skill. A new move comes along when there is room."""
    skill = SKILLS.get(key)
    if skill is None:
        return SkillResult(False, "That skill does not exist.")
    async with db.transaction() as conn:
        await db.lock_skills(user_id, guild_id, conn=conn)
        now = await known(guild_id, user_id, conn=conn)
        problem = now.points.why_not(skill)
        if problem:
            return SkillResult(False, problem)
        rank = now.ranks.get(key, 0) + 1
        takes = skill.is_move and len(now.moves) < TAKE_ALONG
        await db.set_skill_rank(
            user_id,
            guild_id,
            key,
            rank,
            taken=takes,
            conn=conn,
        )
    if not skill.is_move:
        return SkillResult(True, f"**{skill.label}** is {rank} of {skill.most} now.")
    if takes:
        return SkillResult(
            True, f"You learned **{skill.label}** and take it into fights."
        )
    return SkillResult(
        True,
        f"You learned **{skill.label}**. You take {TAKE_ALONG} other moves along; "
        "choose under **My moves**.",
    )


async def take_along(
    guild_id: int,
    user_id: int,
    moves: Collection[str],
) -> SkillResult:
    """Choose which learned moves come into a fight."""
    wanted = list(dict.fromkeys(moves))
    if len(wanted) > TAKE_ALONG:
        return SkillResult(False, f"You can take {TAKE_ALONG} learned moves along.")
    async with db.transaction() as conn:
        await db.lock_skills(user_id, guild_id, conn=conn)
        has = await db.get_skills(user_id, guild_id, conn=conn)
        if any(
            m not in SKILLS or not SKILLS[m].is_move or m not in has for m in wanted
        ):
            return SkillResult(False, "You have not learned that move.")
        await db.set_taken_moves(user_id, guild_id, wanted, conn=conn)
    if not wanted:
        return SkillResult(True, "You only take the move of your character along.")
    names = " and ".join(
        filter(
            None,
            [
                ", ".join(SKILLS[m].label for m in wanted[:-1]),
                SKILLS[wanted[-1]].label,
            ],
        ),
    )
    return SkillResult(True, f"You take **{names}** along.")


async def respec(
    guild_id: int,
    user_id: int,
    tree: str | None = None,
    *,
    seen: int,
) -> SkillResult:
    """Get the points of one tree or of all trees back, for coins.

    *seen* is the price on the screen; an old screen never charges another one.
    """
    level = await _game_level(guild_id, user_id)
    cost = respec_cost(level, one_tree=tree is not None)
    if cost != seen:
        return SkillResult(False, "The price has changed. Look at it again.")
    reason = RESPEC_TREE_REASON if tree else RESPEC_REASON
    try:
        async with db.transaction() as conn:
            await db.lock_skills(user_id, guild_id, conn=conn)
            has = await db.get_skills(user_id, guild_id, conn=conn)
            back = [key for key in has if tree is None or key in _keys(tree)]
            if not back:
                return SkillResult(False, "There is nothing to give back here.")
            balance = await economy_service.debit_in_txn(
                conn,
                guild_id,
                user_id,
                cost,
                reason=reason,
                actor_id=user_id,
            )
            await db.forget_skills(user_id, guild_id, back, conn=conn)
    except economy_service.InsufficientFundsError:
        return SkillResult(False, f"This costs **{cost}** 🪙, and you have less.")
    await bus.emit(
        economy_service.EVT_BALANCE_CHANGED,
        guild_id=guild_id,
        user_id=user_id,
        delta=-cost,
        new_balance=balance,
        reason=reason,
    )
    where = f"the {TREES[tree].stat.label} tree" if tree else "all trees"
    return SkillResult(
        True,
        f"Your points from {where} came back for **{cost}** 🪙. "
        f"You have {balance} 🪙 left.",
    )


def _keys(tree: str) -> set[str]:
    return {skill.key for skill in TREES[tree].skills} if tree in TREES else set()


__all__ = [
    "Known",
    "SkillResult",
    "available_points",
    "known",
    "learn",
    "respec",
    "respec_cost",
    "take_along",
]
