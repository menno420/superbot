"""Where a member can pick their own roles in this server.

Role menus are messages somewhere in the server. A member who wanted one had to
know the channel: every role panel in Help belongs to admins. This lists the
menus the member can actually see, with a link to each.
"""

from __future__ import annotations

import discord

from services import reaction_role_service
from utils.ui_constants import INFO_COLOR
from views.base import HubView

_SHOWN = 10


async def build_role_places(
    interaction: discord.Interaction,
) -> tuple[discord.Embed, discord.ui.View]:
    """Links to the posted role menus this member can see.

    Older emoji bindings are not listed: they are stored without their channel,
    so there is nothing reliable to link to.
    """
    guild = interaction.guild
    embed = discord.Embed(title="🎭 Choose your roles", color=INFO_COLOR)
    lines: list[str] = []
    if guild is not None:
        for menu in await reaction_role_service.list_menus(guild.id):
            channel_id, message_id = menu["channel_id"], menu.get("message_id")
            channel = guild.get_channel(channel_id)
            if (
                not message_id
                or channel is None
                or not _can_see(channel, interaction.user)
            ):
                continue
            title = str(menu.get("title") or "Pick your roles")
            url = f"https://discord.com/channels/{guild.id}/{channel_id}/{message_id}"
            name = discord.utils.escape_markdown(title.replace("]", ")"))[:80]
            lines.append(f"• [{name}]({url}) in <#{channel_id}>")
    embed.description = (
        "\n".join(lines[:_SHOWN])
        if lines
        else "There is no role menu you can use here yet. Ask the server's staff."
    )
    if len(lines) > _SHOWN:
        embed.set_footer(text=f"And {len(lines) - _SHOWN} more.")
    return embed, HubView(interaction.user)


def _can_see(
    channel: discord.abc.GuildChannel,
    member: discord.Member | discord.User,
) -> bool:
    if not isinstance(member, discord.Member):
        return False
    perms = channel.permissions_for(member)
    return perms.view_channel and perms.read_message_history


__all__ = ["build_role_places"]
