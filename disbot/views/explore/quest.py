"""Where each step of the first quest takes you, and how its screen reads.

Every destination is the game's own screen, built the way the game builds it, with
an "↩ Explore" button added so that the way back is one press. The games are not
changed and hold no quest code.
"""

from __future__ import annotations

from typing import Any

import discord

from services import first_quest, game_run_service, quiz_service
from views.games.menu_picture import put_above

#: A screen: its text, its buttons, and its files (``None``: what the view brings).
Panel = tuple[discord.Embed, discord.ui.View, list[discord.File] | None]


async def mining_hub_panel(interaction: discord.Interaction) -> Panel:
    """The mining menu."""
    from views.mining.main_panel import MiningHubView, build_overview_embed

    author, guild_id = interaction.user, interaction.guild_id
    view = MiningHubView(owner_id=author.id)
    if guild_id is None:
        # Mining is guild-only; fall back to the stateless hub embed.
        return view.build_embed(), view, []
    try:
        embed = await build_overview_embed(
            author.id,
            guild_id,
            name=getattr(author, "display_name", None),
        )
    except Exception:  # noqa: BLE001 — navigation must never crash on a read
        embed = view.build_embed()
    await put_above(view, embed, "mining", interaction)
    return embed, view, None


async def _mine_panel(interaction: discord.Interaction, done: bool) -> Panel:
    """The first time straight to the dig buttons, afterwards the mining menu."""
    if done:
        return await mining_hub_panel(interaction)
    from views.mining.grid_mine_view import MineGridView, build_grid_embed

    author, guild_id = interaction.user, interaction.guild_id
    assert guild_id is not None  # noqa: S101 — quests exist in servers only
    embed = await build_grid_embed(author.id, guild_id)
    return embed, MineGridView(author, guild_id), []


async def _hero_panel(interaction: discord.Interaction, done: bool) -> Panel:
    """Choose who to be; once chosen, your character card."""
    author, guild_id = interaction.user, interaction.guild_id
    assert guild_id is not None  # noqa: S101 — quests exist in servers only
    if done:
        from views.mining.character_hub import MiningCharacterHubView
        from views.mining.character_panel import build_character_card

        embed, card = await build_character_card(
            author.id,
            guild_id,
            name=author.display_name,
        )
        view: discord.ui.View = MiningCharacterHubView(author, guild_id)
    else:
        from views.mining.character_choice import build_choice

        embed, view, card = await build_choice(author, guild_id)
    return embed, view, [card] if card is not None else []


async def fishing_panel(interaction: discord.Interaction) -> Panel:
    """The fishing menu."""
    from services import fishing_workflow
    from views.fishing.menu import FishingMenuView, build_menu_embed

    author, guild_id = interaction.user, interaction.guild_id
    assert guild_id is not None  # noqa: S101 — the caller checked
    view = FishingMenuView(author, guild_id)
    embed = build_menu_embed(
        await fishing_workflow.get_energy(author.id, guild_id),
        await fishing_workflow.get_venue(author.id, guild_id),
    )
    await put_above(view, embed, "fishing", interaction)
    return embed, view, None


async def _creature_panel(interaction: discord.Interaction) -> Panel:
    from views.creature.menu import CreatureMenuView, build_menu_embed, load_progress

    author, guild_id = interaction.user, interaction.guild_id
    assert guild_id is not None  # noqa: S101 — quests exist in servers only
    caught, level, _ = await load_progress(author.id, guild_id)
    view = CreatureMenuView(author, guild_id)
    embed = build_menu_embed(caught, level)
    await put_above(view, embed, "creature", interaction)
    return embed, view, None


async def _adventure_panel(interaction: discord.Interaction) -> Panel:
    from views.adventure.menu import AdventureHomeView, home_embed

    view = AdventureHomeView(interaction.user)
    embed = home_embed()
    await put_above(view, embed, "adventure", interaction)
    return embed, view, None


async def _duel_panel(interaction: discord.Interaction) -> Panel:
    """The endless run: the fight against the bot that leaves a record."""
    from views.games.deathmatch_run import DuelRunSetupView

    author, guild_id = interaction.user, interaction.guild_id
    assert guild_id is not None  # noqa: S101 — quests exist in servers only
    view = DuelRunSetupView(
        author,
        await quiz_service.saved_level(guild_id, author.id),
        await game_run_service.best(guild_id, author.id, game_run_service.DEATHMATCH),
    )
    return view.build_embed(), view, []


async def step_panel(
    interaction: discord.Interaction,
    step: first_quest.Step,
    *,
    chosen: bool,
) -> Panel:
    """The screen where this step is done."""
    if step.key == first_quest.HERO:
        return await _hero_panel(interaction, chosen)
    if step.key == first_quest.MINE:
        return await _mine_panel(interaction, step.done)
    if step.key == first_quest.FISH:
        return await fishing_panel(interaction)
    if step.key == first_quest.CATCH:
        return await _creature_panel(interaction)
    if step.feature == first_quest.ADVENTURE:
        return await _adventure_panel(interaction)
    return await _duel_panel(interaction)


_DONE, _NOW, _LATER = "✅", "▶️", "⬜"


def hero_lines(name: str, scene: first_quest.Scene) -> list[str]:
    """Who you are in this world."""
    level = "" if scene.level is None else f" · world level {scene.level}"
    if scene.hero is None:
        return [f"**{name}**{level}"]
    who = f"{scene.hero.emoji} **{scene.hero.label}**"
    if scene.chosen:
        return [f"**{name}** the {who}{level}"]
    if "mining" not in (scene.features or ()):
        # Characters are chosen in mining: do not ask for what cannot be done here.
        return [f"**{name}**{level}"]
    return [
        f"**{name}**{level}",
        f"You have not chosen a hero yet. For now you are a {who}.",
    ]


def quest_lines(scene: first_quest.Scene) -> list[str]:
    """What to do next, and the quest so far."""
    if scene.features is None:
        return ["I could not check which games are open here. Try again in a moment."]
    quest: Any = scene.quest
    if quest is None:
        return ["Your quest could not be read just now. Every place is still open."]
    if not quest.steps:
        return ["No games are open here. Try another channel."]
    step = quest.next
    if step is None:
        return [
            "**Next:** go anywhere. Everything you do trains your hero.",
            "",
            "📜 **First quest**: done 🏅",
        ]
    lines = [
        f"**Next:** {step.emoji} **{step.button}**: {step.how}",
        "",
        f"📜 **First quest** · {quest.done} of {len(quest.steps)}",
    ]
    for each in quest.steps:
        mark = _DONE if each.done else _NOW if each.key == step.key else _LATER
        lines.append(
            f"{mark} **{each.title}**" if mark == _NOW else f"{mark} {each.title}"
        )
    return lines
