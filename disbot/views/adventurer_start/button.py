"""The start message and its one button, which keeps working after a restart."""

from __future__ import annotations

import io

import discord

from core.runtime.interaction_helpers import safe_defer
from core.runtime.persistent_views import PersistentView, register
from services import adventurer_start
from utils.character_card import render_lineup
from utils.ui_constants import MINING_COLOR

_PICTURE = "characters.png"


@register
class AdventurerStartView(PersistentView):
    """One public button for everybody; everything after it is private."""

    SUBSYSTEM = "welcome"
    PANEL_ID = "adventurer_start"
    STANDARD_NAV = False  # a newcomer has no menus to go back to

    @discord.ui.button(
        label="Begin your adventure",
        style=discord.ButtonStyle.success,
        emoji="🧭",
        custom_id="adventurer_start:begin",
    )
    async def begin(
        self,
        interaction: discord.Interaction,
        _: discord.ui.Button,  # type: ignore[type-arg]
    ) -> None:
        member = interaction.user
        if not isinstance(member, discord.Member):
            return
        if not await safe_defer(interaction, ephemeral=True, thinking=True):
            return
        try:
            await _answer(interaction, member)
        except Exception:
            # The reply is still "thinking": say something before it is logged.
            await interaction.edit_original_response(
                content="Something went wrong. Please press the button again.",
            )
            raise


async def _answer(interaction: discord.Interaction, member: discord.Member) -> None:
    from views.mining.character_choice import build_choice

    if not (await adventurer_start.load(member.guild.id)).is_on:
        await interaction.edit_original_response(content=adventurer_start.CLOSED)
        return
    known = await adventurer_start.welcome_back(member)
    if known is not None:
        await interaction.edit_original_response(content=known)
        return
    embed, view, picture = await build_choice(member, member.guild.id, starting=True)
    view.message = await interaction.edit_original_response(
        embed=embed,
        view=view,
        attachments=[picture] if picture is not None else [],
    )


async def post_start_message(
    channel: discord.TextChannel,
    *,
    opens: bool,
) -> discord.Message:
    """Post the start message; *opens* when channels open after choosing."""
    lines = [
        "Everybody here is an adventurer. Press the button, look at the characters "
        "and choose who you are.",
        "",
        "Only you see your choice.",
    ]
    if opens:
        lines[-1] += " After it, the rest of the server opens."
    embed = discord.Embed(
        title=f"🧭 Welcome to {channel.guild.name}"[:256],
        description="\n".join(lines),
        color=MINING_COLOR,
    )
    view = AdventurerStartView()
    png = render_lineup()
    if png is None:
        return await channel.send(embed=embed, view=view)
    embed.set_image(url=f"attachment://{_PICTURE}")
    file = discord.File(io.BytesIO(png), filename=_PICTURE)
    return await channel.send(embed=embed, view=view, file=file)


__all__ = ["AdventurerStartView", "post_start_message"]
