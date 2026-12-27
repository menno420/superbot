"""Private, read-only diagnosis for the channel selected by an owner."""

from __future__ import annotations

import discord

from services.setup_permission_guide import PERMISSIONS
from utils.ui_constants import WARNING_COLOR

_CHECKS = (
    "view_channel",
    "send_messages",
    "embed_links",
    "attach_files",
    "read_message_history",
    "manage_messages",
    "manage_roles",
    "manage_channels",
    "send_messages_in_threads",
    "create_public_threads",
    "create_private_threads",
)


def _rules(overwrite: discord.PermissionOverwrite) -> str:
    lines = []
    for state, label in ((True, "Allow"), (False, "Deny")):
        flags = sorted(
            key.replace("_", " ").title() for key, value in overwrite if value is state
        )
        if flags:
            lines.append(f"{label} · {', '.join(flags)}")
    return "\n".join(lines) or "No explicit allow or deny"


def _clip(value: str) -> str:
    return value if len(value) <= 1024 else value[:1023] + "…"


def _overwrites(channel: discord.abc.GuildChannel) -> str:
    rows: list[str] = []
    targets = channel.overwrites
    for target, overwrite in targets.items():
        name = (
            getattr(target, "display_name", None)
            or getattr(target, "name", None)
            or str(target.id)
        )
        kind = (
            "Role"
            if isinstance(target, discord.Role)
            else "Member"
            if isinstance(target, discord.Member)
            else "Target"
        )
        row = f"**{kind} · {discord.utils.escape_markdown(name)}**\n{_rules(overwrite)}"
        if len("\n".join([*rows, row])) > 960:
            rows.append(
                f"… {len(targets) - len(rows)} more. Review in Edit Channel → Permissions."
            )
            break
        rows.append(row)
    return "\n".join(rows) or "No overwrites."


def channel_details(
    channel: discord.abc.GuildChannel, bot: discord.Member | None
) -> discord.Embed:
    embed = discord.Embed(title=f"Channel Info — {channel.name}", color=WARNING_COLOR)
    embed.add_field(name="Type", value=str(channel.type))
    embed.add_field(
        name="Category", value=channel.category.name if channel.category else "None"
    )
    embed.add_field(name="Position", value=str(channel.position))
    if isinstance(channel, discord.CategoryChannel):
        sync = "This is a category. Synced channels follow its permissions."
    elif channel.category is None:
        sync = "No category to inherit from."
    elif channel.permissions_synced:
        sync = "Synced. Changes to category permissions also apply here."
    else:
        sync = (
            "Not synced. Review local exceptions before syncing. Syncing replaces them."
        )
    embed.add_field(name="Category permissions", value=sync, inline=False)
    if bot is None:
        embed.add_field(
            name="SuperBot access",
            value="Bot membership unavailable. Reopen to check again.",
            inline=False,
        )
    else:
        effective = channel.permissions_for(bot)
        missing = [key for key in _CHECKS if not getattr(effective, key)]
        summary = "Available · " + (
            ", ".join(PERMISSIONS[key].name for key in _CHECKS if key not in missing)
            or "None of the checked permissions"
        )
        if missing:
            summary += "\nUnavailable · " + ", ".join(
                PERMISSIONS[key].name for key in missing
            )
            summary += "\n" + PERMISSIONS[missing[0]].explain()
        embed.add_field(name="SuperBot access", value=_clip(summary), inline=False)
        embed.add_field(
            name="SuperBot member overwrite",
            value=_clip(_rules(channel.overwrites_for(bot))),
            inline=False,
        )
    embed.add_field(name="Overwrites", value=_overwrites(channel), inline=False)
    embed.add_field(
        name="Topic",
        value=_clip(getattr(channel, "topic", None) or "No topic set."),
        inline=False,
    )
    embed.add_field(
        name="Created", value=channel.created_at.strftime("%Y-%m-%d %H:%M:%S")
    )
    embed.add_field(name="ID", value=str(channel.id))
    embed.set_footer(
        text="Read only. !permissions sets Send Messages for a role. Review individual overrides and sync in Discord → Edit Channel → Permissions."
    )
    return embed
