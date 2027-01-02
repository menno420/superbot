"""The link that gives SuperBot the permissions it works with, never Administrator.

Without Administrator and without asked-for permissions Discord makes no bot
role at all, so an owner has nothing to switch on. Pressing this link again
adds the role with exactly these permissions.
"""

from __future__ import annotations

import discord

PERMISSIONS = discord.Permissions(
    view_channel=True,
    send_messages=True,
    send_messages_in_threads=True,
    create_public_threads=True,
    create_private_threads=True,
    manage_threads=True,
    embed_links=True,
    attach_files=True,
    read_message_history=True,
    add_reactions=True,
    use_external_emojis=True,
    manage_messages=True,
    manage_channels=True,
    manage_roles=True,
    moderate_members=True,
    kick_members=True,
    ban_members=True,
    view_audit_log=True,
)


def permission_link(client_id: int, guild: discord.Guild) -> str:
    return discord.utils.oauth_url(
        client_id,
        permissions=PERMISSIONS,
        guild=guild,
        scopes=("bot", "applications.commands"),
    )


def permission_view(client_id: int, guild: discord.Guild) -> discord.ui.View:
    """One link button; Discord handles it without the bot."""
    view = discord.ui.View(timeout=None)
    view.add_item(
        discord.ui.Button(
            label="Review optional permissions in Discord",
            emoji="🔑",
            url=permission_link(client_id, guild),
        )
    )
    return view
