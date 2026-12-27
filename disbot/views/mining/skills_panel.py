"""The skill trees on screen: all six, one of them, and the moves you take along.

Every button edits this one message. What there is to learn is
:mod:`utils.skill_trees`; every change goes through :mod:`services.skill_service`.
"""

from __future__ import annotations

import discord

from core.runtime.interaction_helpers import safe_defer, safe_edit
from services import skill_service
from services.adventure.heroes import HEROES
from services.fights.moves import SPECIALS
from services.skill_service import Known, SkillResult
from utils.skill_trees import (
    RINGS,
    TAKE_ALONG,
    TREE_OF,
    TREES,
    Skill,
    Tree,
    describe,
    is_open,
    spent,
)
from utils.ui_constants import ERROR_COLOR, MINING_COLOR, SUCCESS_COLOR
from views.base import HubView

_ROMAN = ("First ring", "Second ring", "Third ring")


def _points(count: int) -> str:
    return f"**{count}** {'point' if count == 1 else 'points'}"


def _embed(title: str, lines: list[str], result: SkillResult | None) -> discord.Embed:
    color = MINING_COLOR
    if result is not None:
        color = SUCCESS_COLOR if result.ok else ERROR_COLOR
        lines = [f"{'✅' if result.ok else '❌'} {result.message}", "", *lines]
    return discord.Embed(title=title, description="\n".join(lines), color=color)


# ------------------------------------------------------------------- the pages


def overview_embed(now: Known, result: SkillResult | None = None) -> discord.Embed:
    """All six trees, and what there is to spend."""
    points = now.points
    lines = [
        f"You can spend {_points(points.total)}."
        if points.total
        else "You have no points to spend now.",
        "-# A level in a stat gives a point for its tree. A game level gives one for "
        "any tree.",
        "",
    ]
    for tree in TREES.values():
        level = points.levels.get(tree.key, 0)
        line = (
            f"{tree.stat.emoji} **{tree.stat.label}** level {level} · "
            f"{spent(tree, points.ranks)} of {tree.size} learned"
        )
        if level < RINGS[0]:
            line += f"\n-# Opens at level 1. Train it with {tree.stat.trained_by}."
        elif points.here(tree):
            line += f" · {points.here(tree)} to spend here"
        lines.append(line)
    lines += ["", _moves_line(now)]
    return _embed("🌳 Skills", lines, result)


def _moves_line(now: Known) -> str:
    own = SPECIALS[HEROES[now.character].special]
    names = [f"{own.emoji} {own.label}"]
    names += [f"{SPECIALS[m].emoji} {SPECIALS[m].label}" for m in now.moves]
    return f"**Your special moves:** {' · '.join(names)}"


def _skill_lines(skill: Skill, rank: int) -> list[str]:
    if skill.is_move:
        move = SPECIALS[skill.key]
        done = " ✅" if rank else ""
        return [
            f"{move.emoji} **{skill.label}**{done} · special move: {move.description}"
        ]
    dots = "●" * rank + "○" * (skill.most - rank)
    lines = [f"**{skill.label}** {dots}"]
    if rank and rank < skill.most:
        lines.append(f"-# Now: {describe(skill.at(rank))}")
        lines.append(f"-# Next: {describe(skill.at(rank + 1))}")
    else:
        lines.append(f"-# {describe(skill.at(rank or 1))}")
    return lines


def tree_embed(
    now: Known,
    tree: Tree,
    result: SkillResult | None = None,
) -> discord.Embed:
    """One tree: its three rings, with what every skill does."""
    points = now.points
    level = points.levels.get(tree.key, 0)
    lines = [
        f"{tree.stat.label} level **{level}** · {_points(points.own(tree))} for this "
        f"tree and {_points(points.free)} for any tree",
    ]
    for ring, needed in enumerate(RINGS):
        lock = "" if level >= needed else f" 🔒 {tree.stat.label} level {needed}"
        lines += ["", f"__{_ROMAN[ring]}__{lock}"]
        for skill in tree.skills:
            if skill.ring == ring:
                lines += _skill_lines(skill, points.ranks.get(skill.key, 0))
    lines += ["", f"-# Train {tree.stat.label} with {tree.stat.trained_by}."]
    return _embed(f"{tree.stat.emoji} {tree.stat.label} tree", lines, result)


def moves_embed(now: Known, result: SkillResult | None = None) -> discord.Embed:
    own = SPECIALS[HEROES[now.character].special]
    lines = [
        f"You always have the move of your character, and take up to {TAKE_ALONG} "
        "learned moves along. All special moves rest together.",
        "",
        f"{own.emoji} **{own.label}** · {own.description}",
    ]
    for key in now.learned_moves:
        mark = "✅" if key in now.moves else "▫️"
        move = SPECIALS[key]
        lines.append(f"{mark} {move.emoji} **{move.label}** · {move.description}")
    if not now.learned_moves:
        lines += ["", "You have not learned a move yet. Every tree has two."]
    lines += [
        "",
        "-# They count in adventures, in duels with the bot, and in duels with your own "
        "gear.",
    ]
    return _embed("🌟 My moves", lines, result)


# ------------------------------------------------------------------- the views


class _SkillsView(HubView):
    SUBSYSTEM = "mining"

    def __init__(
        self,
        author: discord.Member | discord.User,
        guild_id: int,
        now: Known,
    ) -> None:
        super().__init__(author)
        self.guild_id = guild_id
        self.now = now

    async def known(self) -> Known:
        return await skill_service.known(self.guild_id, self._author.id)

    async def go(
        self,
        interaction: discord.Interaction,
        embed: discord.Embed,
        view: _SkillsView,
    ) -> None:
        await safe_edit(interaction, embed=embed, view=view)
        self.stop()

    async def to_all(
        self,
        interaction: discord.Interaction,
        result: SkillResult | None = None,
    ) -> None:
        now = await self.known()
        view = MiningSkillsView(self._author, self.guild_id, now)
        await self.go(interaction, overview_embed(now, result), view)

    async def to_tree(
        self,
        interaction: discord.Interaction,
        tree: Tree,
        result: SkillResult | None = None,
    ) -> None:
        now = await self.known()
        view = SkillTreeView(self._author, self.guild_id, now, tree)
        await self.go(interaction, tree_embed(now, tree, result), view)


class _BackButton(discord.ui.Button):
    def __init__(self, row: int) -> None:
        super().__init__(
            label="↩ All trees",
            style=discord.ButtonStyle.secondary,
            row=row,
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        if await safe_defer(interaction):
            await self.view.to_all(interaction)  # type: ignore[union-attr]


class _TreeButton(discord.ui.Button):
    def __init__(self, tree: Tree, row: int, *, can_spend: bool) -> None:
        super().__init__(
            label=tree.stat.label,
            emoji=tree.stat.emoji,
            style=(
                discord.ButtonStyle.primary
                if can_spend
                else discord.ButtonStyle.secondary
            ),
            row=row,
        )
        self.tree = tree

    async def callback(self, interaction: discord.Interaction) -> None:
        if await safe_defer(interaction):
            await self.view.to_tree(interaction, self.tree)  # type: ignore[union-attr]


def _can_learn(now: Known, tree: Tree) -> bool:
    return any(not now.points.why_not(skill) for skill in tree.skills)


class MiningSkillsView(_SkillsView):
    """All trees; a tree is blue when there is something to learn in it."""

    def __init__(
        self,
        author: discord.Member | discord.User,
        guild_id: int,
        now: Known,
    ) -> None:
        super().__init__(author, guild_id, now)
        for number, tree in enumerate(TREES.values()):
            self.add_item(
                _TreeButton(tree, number // 3, can_spend=_can_learn(now, tree)),
            )
        self.respec_btn.disabled = not now.ranks

    @discord.ui.button(label="🌟 My moves", style=discord.ButtonStyle.secondary, row=2)
    async def moves_btn(self, interaction: discord.Interaction, _: discord.ui.Button):
        if not await safe_defer(interaction):
            return
        now = await self.known()
        view = MovesView(self._author, self.guild_id, now)
        await self.go(interaction, moves_embed(now), view)

    @discord.ui.button(
        label="♻ Start again",
        style=discord.ButtonStyle.secondary,
        row=2,
    )
    async def respec_btn(self, interaction: discord.Interaction, _: discord.ui.Button):
        if await safe_defer(interaction):
            await open_respec(self, interaction)

    @discord.ui.button(label="🏆 Titles", style=discord.ButtonStyle.secondary, row=2)
    async def titles_btn(self, interaction: discord.Interaction, _: discord.ui.Button):
        if not await safe_defer(interaction):
            return
        # Late import keeps the module-load graph acyclic.
        from views.mining.titles_panel import MiningTitlesView, build_titles_embed

        embed = await build_titles_embed(self._author.id, self.guild_id)
        view = await MiningTitlesView.create(self._author, self.guild_id)
        await safe_edit(interaction, embed=embed, view=view)
        self.stop()

    @discord.ui.button(label="↩ Mining Hub", style=discord.ButtonStyle.secondary, row=3)
    async def back_btn(self, interaction: discord.Interaction, _: discord.ui.Button):
        if not await safe_defer(interaction):
            return
        # Late import keeps the module-load graph acyclic (the hub imports this).
        from views.mining.main_panel import MiningHubView, build_overview_embed

        embed = await build_overview_embed(
            self._author.id,
            self.guild_id,
            name=getattr(self._author, "display_name", None),
        )
        await safe_edit(
            interaction, embed=embed, view=MiningHubView(owner_id=interaction.user.id)
        )
        self.stop()


class _LearnButton(discord.ui.Button):
    def __init__(self, skill: Skill, now: Known) -> None:
        rank = now.ranks.get(skill.key, 0)
        count = "" if skill.most == 1 else f" {rank}/{skill.most}"
        problem = now.points.why_not(skill)
        level = now.points.levels.get(TREE_OF[skill.key].key, 0)
        emoji = "✅" if rank >= skill.most else "➕" if is_open(skill, level) else "🔒"
        super().__init__(
            label=f"{skill.label}{count}",
            emoji=emoji,
            style=(
                discord.ButtonStyle.secondary
                if problem
                else discord.ButtonStyle.success
            ),
            disabled=bool(problem),
            row=min(skill.ring, 1),
        )
        self.skill = skill

    async def callback(self, interaction: discord.Interaction) -> None:
        view = self.view
        assert isinstance(view, SkillTreeView)  # noqa: S101 — only used there
        if view.is_busy or not await safe_defer(interaction):
            await safe_defer(interaction)
            return
        view.is_busy = True  # a double click learns one thing
        result = await skill_service.learn(
            view.guild_id,
            view._author.id,
            self.skill.key,
        )
        await view.to_tree(interaction, view.tree, result)


class SkillTreeView(_SkillsView):
    """One tree: a button per skill."""

    def __init__(
        self,
        author: discord.Member | discord.User,
        guild_id: int,
        now: Known,
        tree: Tree,
    ) -> None:
        super().__init__(author, guild_id, now)
        self.tree = tree
        self.is_busy = False
        for skill in tree.skills:
            self.add_item(_LearnButton(skill, now))
        self.add_item(_BackButton(row=2))


class _MoveSelect(discord.ui.Select):
    def __init__(self, now: Known) -> None:
        super().__init__(
            placeholder=f"Choose up to {TAKE_ALONG} moves to take along",
            min_values=0,
            max_values=min(TAKE_ALONG, len(now.learned_moves)),
            options=[
                discord.SelectOption(
                    label=SPECIALS[key].label,
                    value=key,
                    emoji=SPECIALS[key].emoji,
                    description=SPECIALS[key].description[:100],
                    default=key in now.moves,
                )
                for key in now.learned_moves
            ],
            row=0,
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        view = self.view
        assert isinstance(view, MovesView)  # noqa: S101 — only used there
        if not await safe_defer(interaction):
            return
        result = await skill_service.take_along(
            view.guild_id,
            view._author.id,
            self.values,
        )
        now = await view.known()
        new = MovesView(view._author, view.guild_id, now)
        await view.go(interaction, moves_embed(now, result), new)


class MovesView(_SkillsView):
    """Which learned moves come along."""

    def __init__(
        self,
        author: discord.Member | discord.User,
        guild_id: int,
        now: Known,
    ) -> None:
        super().__init__(author, guild_id, now)
        if now.learned_moves:
            self.add_item(_MoveSelect(now))
        self.add_item(_BackButton(row=1))


# ----------------------------------------------------------------- start again


async def open_respec(view: _SkillsView, interaction: discord.Interaction) -> None:
    now = await view.known()
    await view.go(
        interaction,
        respec_embed(now),
        RespecView(view._author, view.guild_id, now),
    )


def respec_embed(now: Known) -> discord.Embed:
    level = now.points.game_level
    lines = [
        "You forget what you learned and get the points back to spend again.",
        "",
        *(
            f"{tree.stat.emoji} {tree.stat.label}: {_points(spent(tree, now.ranks))}"
            for tree in TREES.values()
            if spent(tree, now.ranks)
        ),
        "",
        f"One tree costs **{skill_service.respec_cost(level, one_tree=True)}** 🪙, all "
        f"of them **{skill_service.respec_cost(level)}** 🪙.",
        "-# Nothing is paid before you press a button.",
    ]
    return _embed("♻ Start again", lines, None)


class _RespecButton(discord.ui.Button):
    def __init__(self, tree: Tree | None, cost: int, row: int) -> None:
        super().__init__(
            label=f"{tree.stat.label if tree else 'Everything'} ({cost} 🪙)",
            emoji=tree.stat.emoji if tree else "♻",
            style=discord.ButtonStyle.primary if tree else discord.ButtonStyle.danger,
            row=row,
        )
        self.tree = tree
        self.cost = cost

    async def callback(self, interaction: discord.Interaction) -> None:
        view = self.view
        assert isinstance(view, RespecView)  # noqa: S101 — only used there
        if not await safe_defer(interaction) or view.is_busy:
            return
        view.is_busy = True  # two presses pay once
        result = await skill_service.respec(
            view.guild_id,
            view._author.id,
            self.tree.key if self.tree else None,
            seen=self.cost,
        )
        await view.to_all(interaction, result)


class RespecView(_SkillsView):
    """Give back one tree or everything; the price is on the buttons."""

    def __init__(
        self,
        author: discord.Member | discord.User,
        guild_id: int,
        now: Known,
    ) -> None:
        super().__init__(author, guild_id, now)
        self.is_busy = False
        level = now.points.game_level
        cost = skill_service.respec_cost(level, one_tree=True)
        used = [tree for tree in TREES.values() if spent(tree, now.ranks)]
        for number, tree in enumerate(used):
            self.add_item(_RespecButton(tree, cost, number // 3))
        self.add_item(_RespecButton(None, skill_service.respec_cost(level), 2))
        self.add_item(_BackButton(row=2))


async def build_skills(
    author: discord.Member | discord.User,
    guild_id: int,
) -> tuple[discord.Embed, MiningSkillsView]:
    """The first page, for every place that opens it."""
    now = await skill_service.known(guild_id, author.id)
    return overview_embed(now), MiningSkillsView(author, guild_id, now)


__all__ = [
    "MiningSkillsView",
    "MovesView",
    "RespecView",
    "SkillTreeView",
    "build_skills",
    "moves_embed",
    "overview_embed",
    "respec_embed",
    "tree_embed",
]
