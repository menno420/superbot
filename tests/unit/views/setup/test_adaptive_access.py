"""Setup access across real Discord permission bits, callbacks and wizard steps."""

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import discord
import pytest

from services import setup_session
from services.setup_capabilities import Action, Status, assess, private_channel
from services.setup_review import DEFAULTS, review


def environment(**flags):
    perms = discord.Permissions(view_channel=True, send_messages=True, **flags)
    guild = SimpleNamespace(id=1, name="Test", owner_id=20, unavailable=False)
    guild.me = SimpleNamespace(
        id=10,
        guild=guild,
        guild_permissions=perms,
        top_role=SimpleNamespace(position=5, id=31),
    )
    channel = MagicMock(spec=discord.TextChannel, id=8, guild=guild)
    channel.permissions_for.return_value = perms
    guild.text_channels = [channel]
    guild.get_channel = {8: channel}.get
    member = MagicMock(spec=discord.Member, id=20, guild=guild)
    member.guild_permissions = discord.Permissions.none()
    return guild, channel, member


def click(user, channel, key=9000):
    it = MagicMock(
        spec=discord.Interaction,
        guild=user.guild,
        user=user,
        channel=channel,
        guild_id=user.guild.id,
        id=key,
    )
    it.response.is_done.side_effect = lambda: it.response.defer.await_count > 0
    it.response.defer = AsyncMock()
    it.response.send_message = AsyncMock()
    it.original_response = AsyncMock()
    it.followup.send = AsyncMock()
    it.followup.edit_message = AsyncMock()
    it.message.id = 42
    return it


@pytest.fixture(autouse=True)
def policy():
    with patch(
        "services.command_access_service.get_policy_snapshot",
        new=AsyncMock(return_value=SimpleNamespace(mode=None)),
    ) as mock:
        yield mock


@pytest.mark.parametrize(
    ("channels", "roles"), [(False, False), (False, True), (True, False), (True, True)]
)
def test_management_is_independent(channels, roles):
    guild, channel, _ = environment(
        manage_channels=channels,
        manage_roles=roles,
        embed_links=True,
        read_message_history=True,
    )
    assert assess(Action.WORKSPACE, guild).available is channels
    assert assess(Action.CREATE_ROLE, guild).available is roles
    assert assess(Action.POST, guild, channel=channel).available
    assert not assess(
        Action.TICKET, guild
    ).available  # no Attach Files for initial overwrites
    guild.me.guild_permissions.attach_files = True
    assert assess(Action.TICKET, guild).available is channels


def test_overrides_in_both_directions_and_recovery():
    guild, channel, _ = environment()
    effective = discord.Permissions(
        view_channel=True, send_messages=True, embed_links=True
    )
    channel.permissions_for.return_value = effective
    assert assess(Action.EMBED, guild, channel=channel).available
    effective.send_messages = False
    result = assess(Action.EMBED, guild, channel=channel)
    assert result.status == Status.OVERRIDE and "send_messages" in result.missing
    effective.send_messages = True
    assert assess(Action.EMBED, guild, channel=channel).available
    assert not assess(Action.FILE, guild, channel=channel).available
    channel.permissions_for.side_effect = discord.Forbidden(
        MagicMock(status=403), "denied"
    )
    assert assess(Action.POST, guild, channel=channel).status == Status.UNKNOWN
    guild.me = None
    assert not assess(Action.CREATE_ROLE, guild).available


def test_hierarchy_and_cross_guild_never_skip_checks():
    guild, channel, member = environment(manage_roles=True, kick_members=True)
    role = SimpleNamespace(guild=guild, id=7, position=5, managed=False)
    assert assess(Action.MANAGE_ROLE, guild, role=role).status == Status.HIERARCHY
    role.position = 2
    assert assess(Action.MANAGE_ROLE, guild, role=role).available
    role.managed = True
    assert not assess(Action.MANAGE_ROLE, guild, role=role).available
    member.top_role = role
    assert not assess(Action.KICK, guild, member=member).available  # owner
    member.id = 81
    assert assess(Action.KICK, guild, member=member).available
    assert not assess(Action.BAN, guild, member=member).available
    channel.guild = SimpleNamespace(id=9)
    assert not assess(Action.POST, guild, channel=channel).available
    assert not private_channel(guild, channel)


@pytest.mark.asyncio
async def test_member_features_never_request_moderation_and_only_one_embed_recommendation():
    guild, channel, _ = environment()
    limited = await review(guild, channel, None, DEFAULTS)
    assert limited.level == "Basic setup"
    assert limited.missing == ("embed_links", "read_message_history", "add_reactions")
    assert limited.summary().count("Embed Links") == 1
    assert "Administrator" not in limited.summary()
    guild.me.guild_permissions.view_channel = False
    assert (
        await review(guild, channel, None, DEFAULTS)
    ).level == "Limited communication"


@pytest.mark.asyncio
async def test_quick_setup_never_discards_advanced_draft():
    with (
        patch.object(
            setup_session,
            "resume_session",
            new=AsyncMock(return_value=SimpleNamespace(current_step="review")),
        ),
        patch.object(setup_session, "_clear_draft", new=AsyncMock()) as clear,
        patch.object(setup_session.db, "set_status", new=AsyncMock()) as status,
    ):
        await setup_session.finish_essential(1)
        clear.assert_not_awaited()
        status.assert_not_awaited()


@pytest.mark.asyncio
async def test_live_check_links_the_missing_permission_to_each_feature():
    guild, channel, _ = environment()
    result = await review(
        guild, channel, None, frozenset({"timeout", "roles", "automod", "workspace"})
    )
    assert any(
        "Spam cleanup" in line and "Manage Messages" in line for line in result.lines
    )
    assert any(
        "Automatic role" in line and "Manage Roles" in line and "by hand" in line
        for line in result.lines
    )
    assert any(
        "Private setup" in line and "Manage Channels" in line and "privately" in line
        for line in result.lines
    )
    assert all("Check access for this action" not in line for line in result.lines)
    guild.me.guild_permissions.manage_messages = True
    channel.permissions_for.return_value = discord.Permissions(
        view_channel=True, send_messages=True
    )
    again = await review(guild, channel, None, frozenset({"automod"}))
    assert any(
        "channel permissions" in line and "Manage Messages" in line
        for line in again.lines
    )
