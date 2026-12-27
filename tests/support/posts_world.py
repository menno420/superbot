"""A small Discord for the tests of posts on a schedule: one bot, servers, channels."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import discord

GUILD = 9_000_000_000_000_000_134
OTHER_GUILD = GUILD + 1
CHANNEL = 501
SECOND_CHANNEL = 502
ROLE = 601
OWNER = 701
ADMIN = 702
MODERATOR = 703


def http_error(status: int, code: int = 0) -> discord.HTTPException:
    kind = {403: discord.Forbidden, 404: discord.NotFound}.get(
        status,
        discord.DiscordServerError if status >= 500 else discord.HTTPException,
    )
    answer = SimpleNamespace(status=status, reason="no")
    return kind(answer, {"code": code, "message": "no"})


class Clock:
    """The time, for the scheduler and the pipeline alike."""

    def __init__(self, now: datetime) -> None:
        self.now = now

    def __call__(self) -> datetime:
        return self.now

    def forward(self, **much: float) -> None:
        self.now += timedelta(**much)


def utc(*parts: int) -> datetime:
    return datetime(*parts, tzinfo=timezone.utc)


def make_channel(guild: Any, channel_id: int, name: str) -> Any:
    channel = MagicMock(spec=discord.TextChannel)
    channel.id, channel.name, channel.guild = channel_id, name, guild
    channel.permissions_for = MagicMock(
        return_value=discord.Permissions(
            view_channel=True, send_messages=True, embed_links=True
        ),
    )
    channel.send = AsyncMock(side_effect=lambda **_: SimpleNamespace(id=12345))
    return channel


def make_role(guild: Any, role_id: int, name: str, **more: Any) -> Any:
    role = MagicMock(spec=discord.Role)
    role.id, role.name, role.guild = role_id, name, guild
    role.managed = more.get("managed", False)
    role.mentionable = more.get("mentionable", True)
    role.is_default = MagicMock(return_value=role_id == guild.id)
    return role


def make_member(guild: Any, user_id: int, **rights: bool) -> Any:
    member = MagicMock(spec=discord.Member)
    member.id, member.guild, member.display_name = user_id, guild, f"m{user_id}"
    member.guild_permissions = discord.Permissions(**rights)
    member.send = AsyncMock()
    return member


def make_guild(guild_id: int = GUILD) -> Any:
    guild = MagicMock(spec=discord.Guild)
    guild.id, guild.name, guild.unavailable = guild_id, "My Server", False
    guild.owner_id, guild.preferred_locale = OWNER, discord.Locale.dutch
    guild.text_channels = [
        make_channel(guild, CHANNEL, "general"),
        make_channel(guild, SECOND_CHANNEL, "events"),
    ]
    guild.roles = [
        make_role(guild, guild_id, "@everyone"),
        make_role(guild, ROLE, "Players"),
        make_role(guild, ROLE + 1, "A bot", managed=True),
    ]
    guild.me = make_member(guild, 1)
    members = {
        OWNER: make_member(guild, OWNER, administrator=True),
        ADMIN: make_member(guild, ADMIN, administrator=True),
        MODERATOR: make_member(guild, MODERATOR, manage_messages=True, ban_members=True),
    }
    guild.owner = members[OWNER]
    guild.get_member = members.get
    guild.get_channel = lambda i: next(
        (c for c in guild.text_channels if c.id == i), None
    )
    guild.get_role = lambda i: next((r for r in guild.roles if r.id == i), None)
    guild.fetch_channel = AsyncMock(side_effect=http_error(404, 10003))
    return guild


class FakeBot:
    def __init__(self, *guilds: Any) -> None:
        self.guilds = list(guilds)
        self.ready, self.closed = True, False

    def is_ready(self) -> bool:
        return self.ready

    def is_closed(self) -> bool:
        return self.closed

    def get_guild(self, guild_id: int) -> Any:
        return next((g for g in self.guilds if g.id == guild_id), None)


def sends(guild: Any) -> int:
    return sum(c.send.await_count for c in guild.text_channels)
