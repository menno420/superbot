"""Where a member can pick their own roles in this server.

Role menus are messages somewhere in the server. A member who wanted one had to
know the channel: every role panel in Help belongs to admins. This lists the
menus the member can actually see, with a link to each.
"""

from __future__ import annotations

import discord

from core.runtime import guild_resources
from services import reaction_role_service
from utils.ui_constants import INFO_COLOR
from views.base import HubView

_SHOWN = 10


async def build_role_places(
    interaction: discord.Interaction,
) -> tuple[discord.Embed, discord.ui.View]:
    """The member's private server-wide directory."""
    embed = await role_places_embed(interaction, here_only=False)
    return embed, HubView(interaction.user)


async def role_places_embed(
    interaction: discord.Interaction,
    *,
    here_only: bool,
) -> discord.Embed:
    """Links to the posted role menus this member can see.

    Older emoji bindings are not listed: they are stored without their channel,
    so there is nothing reliable to link to.
    """
    guild = interaction.guild
    embed = discord.Embed(title="🎭 Choose your roles", color=INFO_COLOR)
    lines: list[str] = []
    if guild is not None:
        menus = await reaction_role_service.list_menus(guild.id)
        member = interaction.user
        if here_only:
            current = guild_resources.resolve_member(guild, member.id)
            if (
                current is None
                or current.guild.id != guild.id
                or not interaction.permissions.view_channel
                or not interaction.permissions.read_message_history
            ):
                embed.description = "I couldn’t check your access. Please try again."
                return embed
            member = current
        for menu in menus:
            channel_id, message_id = menu.get("channel_id"), menu.get("message_id")
            if here_only and (
                menu.get("guild_id") != guild.id or channel_id != interaction.channel_id
            ):
                continue
            if not isinstance(message_id, int) or message_id <= 0 or not channel_id:
                continue
            channel = guild.get_channel(channel_id)
            if channel is None or not _can_see(channel, member):
                continue
            title = " ".join(str(menu.get("title") or "").split()) or "Pick your roles"
            title = title.replace("<", "‹").replace(">", "›").replace("@", "＠")
            url = f"https://discord.com/channels/{guild.id}/{channel_id}/{message_id}"
            name = discord.utils.escape_markdown(title[:80].replace("]", ")"))
            lines.append(f"• [{name}]({url}) in <#{channel_id}>")
    embed.description = (
        "\n".join(lines[:_SHOWN])
        if lines
        else "There is no role menu you can use here yet. Ask the server's staff."
    )
    if here_only and not lines:
        embed.description = (
            "I couldn’t find a role menu you can open in this channel. "
            "Look for a reaction post or ask a moderator where to pick roles."
        )
    if here_only and guild is not None:
        embed.add_field(
            name="Reaction didn’t change your roles?",
            value=(
                "A reaction can stay visible even when the role change was blocked. "
                "Check your roles before trying again. A timer or a second menu, "
                "reaction or reward for the same role can block the whole switch. "
                "Ask a moderator to check the post and the role. "
                "Removing a verification reaction doesn’t remove its role."
            ),
            inline=False,
        )
    if len(lines) > _SHOWN:
        embed.set_footer(text=f"And {len(lines) - _SHOWN} more.")
    return embed


def _can_see(
    channel: discord.abc.GuildChannel,
    member: discord.Member | discord.User,
) -> bool:
    if not isinstance(member, discord.Member):
        return False
    perms = channel.permissions_for(member)
    return perms.view_channel and perms.read_message_history


__all__ = ["build_role_places", "role_places_embed"]
