"""Tests for ``utils.channel_privacy`` — log content containment + log privacy.

Regression for the 2026-12-20 fresh-server test: an edit in the locked setup
channel was copied verbatim into a log channel every member could read, and
the setup-created #mod-log was readable by ``@everyone``.
"""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock

import discord

from utils import channel_privacy as cp


def _role(name: str) -> MagicMock:
    role = MagicMock(spec=discord.Role)
    role.name = name
    return role


def _guild(*roles: MagicMock) -> MagicMock:
    guild = MagicMock(spec=discord.Guild)
    everyone = _role("@everyone")
    guild.default_role = everyone
    guild.roles = [everyone, *roles]
    guild.me = MagicMock(spec=discord.Member)
    return guild


def _channel(guild: MagicMock, viewers: set, overwrites: dict | None = None):
    """A text channel whose ``permissions_for(x).view_channel`` is ``x in viewers``."""
    ch = MagicMock(spec=discord.TextChannel)
    ch.guild = guild
    ch.mention = "<#1>"
    ch.overwrites = overwrites or {}
    ch.permissions_for.side_effect = lambda obj: SimpleNamespace(
        view_channel=obj in viewers,
    )
    return ch


def test_public_source_with_role_deny_blocked_from_log_that_role_reads():
    """Codex P1 (#2482): @everyone can read the source but a role is denied —
    a log that role can read must not get the content."""
    muted = _role("Muted")
    guild = _guild(muted)
    src = _channel(guild, {guild.default_role})  # muted denied
    dest = _channel(guild, {guild.default_role, muted})
    assert cp.content_may_flow(src, dest) is False


def test_source_role_deny_applies_to_members_with_an_allowing_role():
    """A member reads the staff log via Staff but is in a role the source
    explicitly denies — per-member check, not just per-role."""
    staff, banned = _role("Staff"), _role("Banned")
    guild = _guild(staff, banned)
    member = MagicMock(spec=discord.Member)
    banned.members = [member]
    deny = SimpleNamespace(view_channel=False)
    src = _channel(guild, {staff}, overwrites={banned: deny})
    dest = _channel(guild, {staff, member})
    assert cp.content_may_flow(src, dest) is False


def test_source_only_member_deny_is_checked():
    """Codex P1 (#2482): the source denies one staff member individually."""
    staff = _role("Staff")
    guild = _guild(staff)
    member = MagicMock(spec=discord.Member)
    src = _channel(guild, {staff}, overwrites={member: object()})
    dest = _channel(guild, {staff, member})
    assert cp.content_may_flow(src, dest) is False


def test_uncached_source_overwrite_fails_closed():
    guild = _guild()
    src = _channel(guild, {guild.default_role}, overwrites={discord.Object(id=9): 1})
    dest = _channel(guild, {guild.default_role})
    assert cp.content_may_flow(src, dest) is False


def test_public_source_flows_anywhere():
    guild = _guild()
    src = _channel(guild, {guild.default_role})
    dest = _channel(guild, {guild.default_role})
    assert cp.content_may_flow(src, dest) is True


def test_private_source_into_public_log_is_blocked():
    """The reported leak: locked #superbot-setup → public #server-log."""
    guild = _guild()
    src = _channel(guild, set())  # owner/admin only
    dest = _channel(guild, {guild.default_role})
    assert cp.content_may_flow(src, dest) is False


def test_ticket_into_staff_log_flows_when_staff_see_ticket():
    staff = _role("Staff")
    guild = _guild(staff)
    ticket = _channel(guild, {staff})
    staff_log = _channel(guild, {staff})
    assert cp.content_may_flow(ticket, staff_log) is True


def test_private_source_into_log_readable_by_other_role_is_blocked():
    staff, events = _role("Staff"), _role("Events")
    guild = _guild(staff, events)
    src = _channel(guild, {staff})
    dest = _channel(guild, {staff, events})
    assert cp.content_may_flow(src, dest) is False


def test_member_overwrite_on_log_is_checked():
    guild = _guild()
    outsider = MagicMock(spec=discord.Member)
    src = _channel(guild, set())
    dest = _channel(guild, {outsider}, overwrites={outsider: object()})
    assert cp.content_may_flow(src, dest) is False


def test_uncached_member_overwrite_fails_closed():
    guild = _guild()
    src = _channel(guild, set())
    dest = _channel(guild, set(), overwrites={discord.Object(id=5): object()})
    assert cp.content_may_flow(src, dest) is False


def test_an_overwrite_for_someone_who_left_does_not_block():
    """Old servers keep these; one would have kept a channel off the starboard."""
    guild = _guild()
    gone = discord.Object(id=5, type=discord.User)
    src = _channel(guild, {guild.default_role}, overwrites={gone: object()})
    dest = _channel(guild, {guild.default_role})
    guild.chunked = False  # they may only be missing from the cache
    assert cp.content_may_flow(src, dest) is False
    guild.chunked = True
    assert cp.content_may_flow(src, dest) is True


def test_errors_fail_closed():
    guild = _guild()
    src = _channel(guild, set())
    dest = _channel(guild, set())
    dest.permissions_for.side_effect = RuntimeError("boom")
    assert cp.content_may_flow(src, dest) is False
    assert cp.content_may_flow(None, dest) is False


def test_private_thread_never_flows():
    guild = _guild()
    thread = MagicMock(spec=discord.Thread)
    thread.type = discord.ChannelType.private_thread
    thread.parent = _channel(guild, {guild.default_role})
    dest = _channel(guild, set())
    assert cp.is_visible_to_everyone(thread) is False
    assert cp.content_may_flow(thread, dest) is False


def test_public_thread_uses_parent_visibility():
    guild = _guild()
    thread = MagicMock(spec=discord.Thread)
    thread.type = discord.ChannelType.public_thread
    thread.parent = _channel(guild, {guild.default_role})
    assert cp.is_visible_to_everyone(thread) is True


def test_staff_only_overwrites_hide_from_everyone():
    staff = _role("Staff")
    guild = _guild(staff)
    ow = cp.staff_only_overwrites(guild, [staff, None, guild.default_role])
    assert ow[guild.default_role].view_channel is False
    assert ow[guild.me].view_channel is True
    assert ow[guild.me].send_messages is True
    assert ow[staff].view_channel is True
    assert ow[staff].send_messages is False
    assert len(ow) == 3


def test_public_log_warning():
    guild = _guild()
    public = _channel(guild, {guild.default_role})
    private = _channel(guild, set())
    warning = cp.public_log_warning(public)
    assert warning is not None
    assert "<#1>" in warning
    assert "everyone" in warning
    assert cp.public_log_warning(private) is None
    assert cp.public_log_warning(None) is None
