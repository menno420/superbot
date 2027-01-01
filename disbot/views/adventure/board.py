"""A lasting "start here" panel for a channel.

``/adventure`` opens a private menu that only its caller sees and that expires,
so a newcomer opening the adventure channel finds old stories and no way in.
Staff post this panel once. Its buttons are ids under the adventure prefix, so
the cog's router handles them before and after a restart, and every answer is
private to the member who pressed.
"""

from __future__ import annotations

from typing import Any

import discord

from core.runtime.interaction_helpers import safe_defer, safe_followup
from services import adventure_service as service
from services import command_reach
from services.adventure.heroes import HEROES
from services.adventure.story import stories
from services.adventure_service import AdventureError, Game
from services.setup_capabilities import embed_post_problem
from utils.discord_retry import DISCORD_ERRORS
from views.adventure.menu import SetupView, show_adventures
from views.adventure.render import (
    ADVENTURE_COLOR,
    ADVENTURE_EMOJI,
    NO_PINGS,
    AdventureButtons,
    custom_id,
    fight_help,
    hero_line,
)

#: The second part of the board's ids: ``adventure:board:<what>``.
BOARD = "board"


def board_embed() -> discord.Embed:
    lines = [
        "A story you play right here: you choose what your hero does and dice "
        "decide whether it works. Alone or with up to 4 players. No experience "
        "needed.",
        "",
        "**1.** Start a story, or join one that is waiting.",
        "**2.** Everyone picks a hero, then the host presses **Begin**.",
        "**3.** Each turn, tap what you want to do.",
        "",
    ]
    lines += [
        f"{story.emoji} **{story.title}** · {story.minutes}"
        for story in stories().values()
    ]
    return discord.Embed(
        title=f"{ADVENTURE_EMOJI} Start an adventure",
        description="\n".join(lines),
        color=ADVENTURE_COLOR,
    )


def board_buttons() -> AdventureButtons:
    view = AdventureButtons()
    for what, label, emoji, style in (
        ("start", "Start a story", "▶️", discord.ButtonStyle.success),
        ("join", "Join a party", "🙋", discord.ButtonStyle.primary),
        ("mine", "My adventures", "📖", discord.ButtonStyle.secondary),
        ("how", "How to play", "❓", discord.ButtonStyle.secondary),
    ):
        view.button(custom_id(BOARD, what), label, emoji, style)
    return view


def how_embed() -> discord.Embed:
    lines = [
        "**Each turn** read the scene and tap one choice. You can change it until "
        "everyone has chosen. In a party most votes win; a tie is random.",
        "**Dice:** the percentage beside a choice is its chance to work. Your "
        "hero's skills and your companions' help raise it.",
        "**Fights:**",
        fight_help(),
        "**Taking a break:** *Take your time* gives a day per turn. A story "
        "nobody plays is paused for up to 14 days; find it under "
        "**My adventures** and press **Go on**.",
        "",
        "**Heroes**",
    ]
    lines += [hero_line(key) for key in HEROES]
    return discord.Embed(
        title="❓ How to play",
        description="\n".join(lines),
        color=ADVENTURE_COLOR,
    )


def parties_embed(games: list[Game]) -> discord.Embed:
    lines = []
    for game in games:
        story = game.story
        if story is None:
            continue
        link = (
            f"https://discord.com/channels/{game.guild_id}/"
            f"{game.channel_id}/{game.lobby_id}"
        )
        lines.append(
            f"{story.emoji} **{story.title}** · <@{game.host_id}> · "
            f"{len(game.party)}/4\n[Open it and pick a hero]({link})"
        )
    if not lines:
        lines = [
            "Nobody is waiting for players right now.",
            "Press **Start a story**: your invitation stays open for others to "
            "join, and you can also begin alone.",
        ]
    return discord.Embed(
        title="🙋 Parties waiting for players",
        description="\n".join(lines)[:4096],
        color=ADVENTURE_COLOR,
    )


async def post_board(guild: Any, channel: Any, member: Any) -> discord.Message:
    """Post the panel in this channel (raises AdventureError)."""
    if guild is None or not hasattr(channel, "permissions_for"):
        raise AdventureError("Do this in a channel of a server.")
    refusal = await command_reach.public_refusal("adventure", channel, member)
    if refusal:
        raise AdventureError(refusal)
    problem = embed_post_problem(guild, channel)
    if problem:
        raise AdventureError(problem)
    view = board_buttons()
    try:
        return await channel.send(
            embed=board_embed(), view=view, allowed_mentions=NO_PINGS
        )
    except DISCORD_ERRORS as exc:
        raise AdventureError(
            "Discord did not accept the message. Please try again."
        ) from exc
    finally:
        view.stop()  # the router handles its presses


async def board_press(interaction: discord.Interaction, what: str) -> None:
    """Answer one of the panel's buttons, privately."""
    if what == "mine":
        await show_adventures(interaction)  # it acknowledges the press itself
        return
    if what not in ("start", "join", "how"):
        return
    if not await safe_defer(interaction, ephemeral=True, thinking=True):
        return
    if what == "how":
        await safe_followup(interaction, embed=how_embed(), ephemeral=True)
        return
    if what == "join":
        games = [
            game
            for game in await service.waiting_parties(interaction.guild_id or 0)
            if _may_see(interaction, game.channel_id)
        ]
        await safe_followup(interaction, embed=parties_embed(games), ephemeral=True)
        return
    view = await SetupView.of(interaction)
    # The press came from the public panel; timeouts must edit this private page.
    view.message = await safe_followup(
        interaction, embed=view.build_embed(), view=view, ephemeral=True
    )


def _may_see(interaction: discord.Interaction, channel_id: int) -> bool:
    """Whether the member can open the channel an invitation is in."""
    guild = interaction.guild
    channel = guild.get_channel_or_thread(channel_id) if guild else None
    if channel is None:
        return False
    return channel.permissions_for(interaction.user).view_channel


__all__ = [
    "BOARD",
    "board_buttons",
    "board_embed",
    "board_press",
    "how_embed",
    "parties_embed",
    "post_board",
]
