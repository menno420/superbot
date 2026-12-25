"""A ticket guild with only the permissions in the channel creation template."""

from unittest.mock import AsyncMock, MagicMock

import discord


def ticket_guild(staff_id=99, gid=1):
    guild = MagicMock(id=gid, owner_id=30, unavailable=False)
    guild.name = "Test"
    guild.default_role = MagicMock(spec=discord.Role, id=gid, guild=guild)
    guild.me = MagicMock(id=44, guild=guild)
    guild.me.guild_permissions = discord.Permissions(
        view_channel=True,
        send_messages=True,
        embed_links=True,
        read_message_history=True,
        attach_files=True,
        manage_channels=True,
    )
    staff = MagicMock(spec=discord.Role, id=staff_id, guild=guild, mention="@Staff")
    staff.permissions = discord.Permissions.none()
    guild.get_role.side_effect = {staff_id: staff, gid: guild.default_role}.get
    guild.fetch_channel = AsyncMock(
        side_effect=discord.NotFound(MagicMock(status=404), "gone")
    )
    guild.get_channel.return_value = None
    return guild


def private_text(guild, channel_id, staff_id, *, opener_id=None, public=False):
    channel = MagicMock(spec=discord.TextChannel)
    channel.guild, channel.id = guild, channel_id
    channel.mention = f"<#{channel_id}>"
    channel.type = discord.ChannelType.text
    channel.overwrites = {
        guild.default_role: discord.PermissionOverwrite(view_channel=public),
        guild.get_role(staff_id): discord.PermissionOverwrite(view_channel=True),
        guild.me: discord.PermissionOverwrite(view_channel=True),
    }
    if opener_id:
        opener = MagicMock(spec=discord.Member, id=opener_id, guild=guild)
        channel.overwrites[opener] = discord.PermissionOverwrite(view_channel=True)
    channel.overwrites_for.side_effect = channel.overwrites.get

    def permissions_for(target):
        if target is guild.default_role:
            return discord.Permissions(
                view_channel=channel.overwrites[target].view_channel
            )
        return guild.me.guild_permissions

    channel.permissions_for.side_effect = permissions_for
    channel.send = AsyncMock()
    channel.delete = AsyncMock()
    channel.edit = AsyncMock()
    return channel
