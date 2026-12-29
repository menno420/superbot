"""Explore world hub — the federated open-world "town square" (spine PR 1).

This is the top-level hub a player walks out into, and the front door of the RPG:
it says who your hero is, what to do next and how far your first quest is
(:mod:`services.first_quest`). It routes you into each registered game's own
world: **Mine** opens the mining hub, **Fish** the fishing menu. The world list is
discovered from
:mod:`services.world_registry`, so a future world (pets, survival) docks in by
registering a :class:`~services.world_registry.WorldEntry` at its own setup —
no edit to this hub.

Design mirrors the proven registry-driven Games hub (``views/games/hub.py``):
one button per registered entry, clicking it edits the panel in place.

Re-parenting note (plan §4): the mining ``🗺️ Explore`` button now forwards here
(it used to open a mining-local stub, ``views/mining/explore_hub.py``, retired
in this PR). The world hub's **Mine** entry walks back into the mining hub, so
existing players keep a working panel.

Two builds of the same view. :func:`build_explore_panel` reads the member and the
place, and is what every async caller uses. The plain constructors stay for
callers that cannot wait (the mining menu's Explore button): that screen lists the
places and offers **My quest**, which loads the rest. Every press checks again
whether the game is still on here, so an old screen cannot open a switched-off one.

Plan: ``docs/planning/explore-hub-federated-world-plan-2026-06-19.md`` §4 (PR 1).
"""

from __future__ import annotations

import logging

import discord

from core.runtime.interaction_helpers import safe_defer, safe_edit, safe_followup
from services import first_quest
from services.world_registry import (
    WorldEntry,
    get_world_entries,
    register_world_entry,
)
from utils.subsystem_registry import SUBSYSTEMS
from utils.ui_constants import GAME_COLOR
from views.base import HubView
from views.explore import quest as quest_screens
from views.games.menu_picture import put_above
from views.navigation import attach_back_button, carry_back, help_nav_attachments

logger = logging.getLogger("bot.views.explore")


# ---------------------------------------------------------------------------
# Built-in world openers (the view layer owns these — they may import views).
# Each opener runs *after* the hosting button has deferred the interaction, so
# it edits the original panel message in place via ``safe_edit``.
# ---------------------------------------------------------------------------


async def _open_mining_world(
    interaction: discord.Interaction,
    view: discord.ui.View,
) -> None:
    """Enter the mining world — swaps the panel to the mining hub."""
    embed, mining_view, files = await quest_screens.mining_hub_panel(interaction)
    await safe_edit(
        interaction,
        embed=embed,
        view=mining_view,
        attachments=help_nav_attachments(mining_view) if files is None else files,
    )


async def _open_fishing_world(
    interaction: discord.Interaction,
    view: discord.ui.View,
) -> None:
    """Enter the fishing world: swaps the panel to the fishing menu."""
    if interaction.guild_id is None:
        return
    embed, menu, _ = await quest_screens.fishing_panel(interaction)
    await safe_edit(
        interaction,
        embed=embed,
        view=menu,
        attachments=help_nav_attachments(menu),
    )
    menu.message = interaction.message  # type: ignore[attr-defined]


# ---------------------------------------------------------------------------
# Default world registration (idempotent).
# ---------------------------------------------------------------------------

_DEFAULT_ENTRIES: tuple[WorldEntry, ...] = (
    WorldEntry(
        key="mining",
        label="Mine",
        emoji="⛏️",
        description="Dig for ore and make better gear.",
        opener=_open_mining_world,
        order=10,
    ),
    WorldEntry(
        key="fishing",
        label="Fish",
        emoji="🎣",
        description="Catch fish from the shore or a boat.",
        opener=_open_fishing_world,
        order=20,
    ),
)


def ensure_default_world_entries() -> None:
    """Register the built-in worlds (Mine · Fish). Idempotent.

    Called whenever the world hub is built so the entries always exist, even
    after a test resets the registry. Subsystems added later register their own
    entries at their cog setup instead of being listed here.
    """
    for entry in _DEFAULT_ENTRIES:
        register_world_entry(entry)


# ---------------------------------------------------------------------------
# Embed + view
# ---------------------------------------------------------------------------

_OFF_HERE = "That is turned off here now, or not for you."
_FAILED = "That could not be opened just now. Please try again."


def build_world_hub_embed(
    scene: first_quest.Scene | None = None,
    *,
    name: str = "",
) -> discord.Embed:
    """The town square: your hero and quest, or just the places without *scene*."""
    ensure_default_world_entries()
    if scene is not None:
        lines = [
            *quest_screens.hero_lines(name, scene),
            "",
            *quest_screens.quest_lines(scene),
        ]
        return discord.Embed(
            title="🗺️ Explore",
            description="\n".join(lines),
            color=GAME_COLOR,
        )
    embed = discord.Embed(
        title="🗺️ Explore",
        description=(
            "The town square: one hero, many places. What you do in one helps in "
            "another."
        ),
        color=GAME_COLOR,
    )
    entries = get_world_entries()
    if entries:
        lines = [f"{e.emoji} **{e.label}**: {e.description}".strip() for e in entries]
        embed.description += "\n\n" + "\n".join(lines)
    else:
        embed.add_field(
            name="No worlds yet",
            value="No worlds are registered yet — check back soon.",
            inline=False,
        )
    return embed


async def build_explore_panel(
    source: discord.Interaction,
    author: discord.Member | discord.User,
    guild_id: int | None,
) -> tuple[discord.Embed, ExploreWorldHubView]:
    """The front door as *author* sees it now.

    *source* says where the screen will be: an interaction, or the stand-in a
    prefix command makes. In direct messages there is no hero and no quest.
    """
    ensure_default_world_entries()
    scene = await first_quest.look(source) if guild_id is not None else None
    embed = build_world_hub_embed(scene, name=getattr(author, "display_name", ""))
    view = ExploreWorldHubView(author, guild_id, scene=scene)
    await put_above(view, embed, "world", source)
    return embed, view


async def _redraw(
    interaction: discord.Interaction,
    old: ExploreWorldHubView,
) -> None:
    """Read everything again and show it on the same message."""
    embed, view = await build_explore_panel(interaction, old._author, old.guild_id)
    carry_back(old, view)
    view.message = interaction.message
    if await safe_edit(
        interaction,
        embed=embed,
        view=view,
        attachments=help_nav_attachments(view),
    ):
        old.stop()


def _attach_way_back(screen: discord.ui.View, hub: ExploreWorldHubView) -> None:
    """Give a game's screen one button back to this town square."""

    async def _explore(
        interaction: discord.Interaction,
    ) -> tuple[discord.Embed, discord.ui.View]:
        embed, view = await build_explore_panel(
            interaction,
            interaction.user,
            interaction.guild_id,
        )
        carry_back(hub, view)  # "Back to Games" or "Mining Hub" comes along
        view.message = interaction.message
        return embed, view

    attach_back_button(
        screen,
        label="↩ Explore",
        custom_id="explore:back",
        parent_builder=_explore,
        row=4,
        error_message="Could not reload Explore. Please try again.",
    )


class _QuestButton(discord.ui.Button):
    """One step of the quest: straight to where it is done."""

    def __init__(self, step: first_quest.Step, *, is_next: bool, row: int) -> None:
        super().__init__(
            label=f"{'✅' if step.done else step.emoji} {step.button}",
            style=(
                discord.ButtonStyle.success
                if is_next
                else discord.ButtonStyle.secondary
                if step.done
                else discord.ButtonStyle.primary
            ),
            custom_id=f"explore:quest:{step.key}",
            row=row,
        )
        self.step = step

    async def callback(self, interaction: discord.Interaction) -> None:
        if not await safe_defer(interaction):
            return
        hub = self.view
        if not isinstance(hub, ExploreWorldHubView):
            return
        try:
            scene = await first_quest.look(interaction)
            step = scene.quest.step(self.step.key) if scene.quest else None
            if step is None or step.feature != self.step.feature:
                # Turned off, or now done another way: show what is true now.
                await _redraw(interaction, hub)
                message = _FAILED if scene.quest is None else _OFF_HERE
                await safe_followup(interaction, message, ephemeral=True)
                return
            embed, screen, files = await quest_screens.step_panel(
                interaction,
                step,
                chosen=scene.chosen,
            )
        except Exception:  # noqa: BLE001 — navigation must not crash
            logger.warning(
                "explore: step %s did not open",
                self.step.key,
                exc_info=True,
            )
            await safe_followup(interaction, _FAILED, ephemeral=True)
            return
        _attach_way_back(screen, hub)
        screen.message = interaction.message  # type: ignore[attr-defined]
        if await safe_edit(
            interaction,
            embed=embed,
            view=screen,
            attachments=help_nav_attachments(screen) if files is None else files,
        ):
            hub.stop()


class _WorldButton(discord.ui.Button):
    """A direct world button on the Explore hub.

    Defers, checks that the game is still on here, then dispatches to the entry's
    opener (or a generic coming-soon card when an entry has no opener yet).
    """

    def __init__(self, *, entry: WorldEntry, row: int) -> None:
        super().__init__(
            label=f"{entry.emoji} {entry.label}".strip()[:80],
            style=discord.ButtonStyle.primary,
            custom_id=f"explore:open:{entry.key}",
            row=row,
        )
        self._entry = entry

    async def callback(self, interaction: discord.Interaction) -> None:
        if not await safe_defer(interaction):
            return
        view = self.view
        if not isinstance(view, ExploreWorldHubView):
            return
        if interaction.guild_id is not None and self._entry.key in SUBSYSTEMS:
            features = await first_quest.open_features(interaction)
            if features is None or self._entry.key not in features:
                await safe_followup(interaction, _OFF_HERE, ephemeral=True)
                return
        opener = self._entry.opener
        if opener is None:
            await safe_edit(
                interaction,
                embed=_coming_soon_embed(self._entry),
                view=view,
                attachments=[],
            )
            return
        await opener(interaction, view)


class _MyQuestButton(discord.ui.Button):
    """On the screen built without reading anything: load the hero and quest."""

    def __init__(self, *, row: int) -> None:
        super().__init__(
            label="🧭 My quest",
            style=discord.ButtonStyle.success,
            custom_id="explore:my_quest",
            row=row,
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        if not await safe_defer(interaction):
            return
        view = self.view
        if isinstance(view, ExploreWorldHubView):
            await _redraw(interaction, view)


class _WorldCardButton(discord.ui.Button):
    """Show the read-only cross-game world card in place (spine PR 3).

    Keeps ``view=self`` so the other buttons stay, and turns into the way back.
    """

    def __init__(self, *, row: int) -> None:
        super().__init__(
            label="🪪 World Card",
            style=discord.ButtonStyle.secondary,
            custom_id="explore:world_card",
            row=row,
        )
        self._showing = False

    async def callback(self, interaction: discord.Interaction) -> None:
        if not await safe_defer(interaction):
            return
        view = self.view
        if not isinstance(view, ExploreWorldHubView):
            return
        if self._showing:
            await _redraw(interaction, view)
            return
        # Lazy import keeps the hub's import surface free of the card module.
        from views.explore.world_card import build_world_card_embed

        embed = await build_world_card_embed(interaction.user, view.guild_id)
        self._showing = True
        self.label = "↩ Town square"
        await safe_edit(interaction, embed=embed, view=view, attachments=[])


def _coming_soon_embed(entry: WorldEntry) -> discord.Embed:
    """Generic card for a registered world that has no opener yet."""
    embed = discord.Embed(
        title=f"{entry.emoji} {entry.label} — coming soon".strip(),
        description=(
            f"{entry.description}\n\nThis world is still being built. Pick "
            "another place above for now."
        ),
        color=GAME_COLOR,
    )
    embed.set_footer(text="Pick another world above to continue.")
    return embed


class ExploreWorldHubView(HubView):
    """The federated Explore world hub.

    Registry-driven: built-in worlds are registered via
    :func:`ensure_default_world_entries`; later subsystems register their own
    :class:`~services.world_registry.WorldEntry` at setup. The view contains no
    game logic — each button forwards into that world's own panel/commands.

    With a *scene* the quest steps come first, one button each, and a place a step
    already leads to gets no second button. Places whose game is off here are left
    out.
    """

    SUBSYSTEM = "games"

    def __init__(
        self,
        author: discord.Member | discord.User,
        guild_id: int | None,
        *,
        scene: first_quest.Scene | None = None,
    ) -> None:
        super().__init__(author)
        self.guild_id = guild_id
        ensure_default_world_entries()
        entries = get_world_entries()
        steps = scene.quest.steps if scene and scene.quest else ()
        if scene is not None:
            features = scene.features or frozenset()
            led_to = {first_quest.PLACE_OF.get(s.key) for s in steps}
            led_to.discard(None)
            entries = [
                e
                for e in entries
                if e.key not in led_to
                and (e.key in features or e.key not in SUBSYSTEMS)
            ]
        next_step = scene.quest.next if scene and scene.quest else None
        for step in steps:
            is_next = next_step is not None and step.key == next_step.key
            self.add_item(_QuestButton(step, is_next=is_next, row=0))
        # Discord allows 5 rows × 5 buttons. The curated world set is small;
        # two a row line up on a phone, and the rows hold six to eight worlds.
        first_row = 1 if steps else 0
        for index, entry in enumerate(entries):
            self.add_item(_WorldButton(entry=entry, row=first_row + index // 2))
        # The cross-game identity card sits on the row below the worlds (PR 3).
        last_row = min(3, first_row + (len(entries) + 1) // 2)
        if scene is None and guild_id is not None:
            self.add_item(_MyQuestButton(row=last_row))
        self.add_item(_WorldCardButton(row=last_row))


__all__ = [
    "ExploreWorldHubView",
    "build_explore_panel",
    "build_world_hub_embed",
    "ensure_default_world_entries",
]
