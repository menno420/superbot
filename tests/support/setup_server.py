"""A small server for the setup screens: real permission objects, no Discord."""

from __future__ import annotations

from types import SimpleNamespace

import discord


class Channel(SimpleNamespace):
    """A text channel; ``private`` ones are only for staff."""

    @property
    def mention(self) -> str:
        return f"#{self.name}"

    def permissions_for(self, target):
        if target is self.guild.default_role:
            return discord.Permissions(view_channel=not self.private)
        return discord.Permissions.all_channel()

    def overwrites_for(self, _target):
        return discord.PermissionOverwrite(view_channel=False if self.private else None)


def make_server(*, permissions: discord.Permissions | None = None):
    guild = SimpleNamespace(id=1, name="Showcase", owner_id=99, unavailable=False)
    guild.default_role = SimpleNamespace(id=1, guild=guild)
    guild.me = SimpleNamespace(
        id=2, guild_permissions=permissions or discord.Permissions.all()
    )
    guild.text_channels, guild.voice_channels = [], []
    guild.categories, guild.roles, guild.channels = [], [], []

    def add(number: int, name: str, *, private: bool = False) -> Channel:
        channel = Channel(
            id=number,
            name=name,
            guild=guild,
            private=private,
            category_id=None,
            overwrites={},
            type=discord.ChannelType.text,
        )
        guild.text_channels.append(channel)
        guild.channels.append(channel)
        return channel

    guild.add = add
    guild.get_channel = lambda n: next((c for c in guild.channels if c.id == n), None)
    guild.get_role = lambda n: next((r for r in guild.roles if r.id == n), None)
    return guild


__all__ = ["Channel", "make_server"]
