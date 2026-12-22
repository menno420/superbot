"""Turning a feature off in a channel counts at every way in (not only on paper).

Until 2026-12-22 the choice was saved, shown and audited, and nothing asked it.
"""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import discord
import pytest

from cogs.bootstrap_access_cog import BootstrapAccessCog
from core.runtime import guild_config, message_pipeline
from governance import GovernanceContext, resolver
from governance.cache import invalidate_guild_cache
from services import command_routing

# ruff: noqa: S101

GUILD, OFF_HERE, ELSEWHERE = 1, 10, 11


@pytest.fixture(autouse=True)
def _games_off_in_one_channel(monkeypatch):
    guild_config._reset_for_tests()
    invalidate_guild_cache(GUILD)
    rows = [
        {
            "scope_type": "channel",
            "scope_id": OFF_HERE,
            "cog_name": feature,
            "enabled": False,
        }
        for feature in ("games", "xp", "automod")
    ]
    monkeypatch.setattr(
        command_routing.db, "list_for_guild", AsyncMock(return_value=rows)
    )
    yield
    guild_config._reset_for_tests()
    invalidate_guild_cache(GUILD)


def _channel(channel_id):
    guild = MagicMock(id=GUILD)
    guild.get_channel.return_value = None
    return MagicMock(id=channel_id, category_id=None, guild=guild)


def _member():
    return SimpleNamespace(id=5, guild_permissions=discord.Permissions.none())


@pytest.fixture
def access_allows():
    """Command access itself says yes, so only the feature's choice decides."""
    allowed = SimpleNamespace(allowed=True)
    with (
        patch("core.runtime.command_access.from_prefix_ctx", AsyncMock()),
        patch("core.runtime.command_access.from_interaction", AsyncMock()),
        patch(
            "core.runtime.command_access.resolve_command_access",
            AsyncMock(return_value=allowed),
        ),
    ):
        yield


@pytest.mark.asyncio
@pytest.mark.parametrize(("channel_id", "runs"), [(OFF_HERE, False), (ELSEWHERE, True)])
@pytest.mark.parametrize("name", ["blackjack", "rps"])
async def test_a_typed_command(access_allows, channel_id, runs, name):
    ctx = MagicMock(channel=_channel(channel_id), author=_member(), send=AsyncMock())
    ctx.command = SimpleNamespace(name=name, qualified_name=name, cog=None)
    assert await BootstrapAccessCog(MagicMock())._channel_guard(ctx) is runs
    assert ctx.send.await_count == (0 if runs else 1)


@pytest.mark.asyncio
@pytest.mark.parametrize("name", ["help", "settings", "setup"])
async def test_the_way_back_stays_open(access_allows, name):
    ctx = MagicMock(channel=_channel(OFF_HERE), author=_member(), send=AsyncMock())
    ctx.command = SimpleNamespace(name=name, qualified_name=name, cog=None)
    assert await BootstrapAccessCog(MagicMock())._channel_guard(ctx)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("kind", "messages"),
    [
        (discord.InteractionType.application_command, 1),
        (discord.InteractionType.autocomplete, 0),
    ],
)
async def test_a_slash_command(access_allows, kind, messages):
    interaction = MagicMock(
        type=kind,
        channel=_channel(OFF_HERE),
        user=_member(),
        command=SimpleNamespace(qualified_name="blackjack", binding=None, cog=None),
    )
    interaction.response.is_done.return_value = False
    interaction.response.send_message = AsyncMock()
    assert not await BootstrapAccessCog(MagicMock())._slash_access_check(interaction)
    assert interaction.response.send_message.await_count == messages


@pytest.mark.asyncio
async def test_help_and_permanent_buttons():
    with patch.object(resolver, "_fetch_all_visibility", AsyncMock(return_value={})):
        seen = {
            channel_id: await resolver.get_visible_subsystems(
                GovernanceContext(
                    guild_id=GUILD, channel_id=channel_id, member_tier="user"
                )
            )
            for channel_id in (OFF_HERE, ELSEWHERE)
        }
    assert seen[ELSEWHERE] - seen[OFF_HERE] >= {"games", "blackjack", "xp"}
    assert "help" in seen[OFF_HERE]


@pytest.mark.asyncio
async def test_what_happens_by_itself_rests_but_protection_does_not():
    message = SimpleNamespace(guild=SimpleNamespace(id=GUILD), channel=_channel(OFF_HERE))
    resting = await message_pipeline._stages_turned_off(message)
    assert resting == {"xp", "counting", "chain", "rps_tournament"}
    message.channel = _channel(ELSEWHERE)
    assert not await message_pipeline._stages_turned_off(message)


def test_every_resting_stage_exists():
    """A renamed stage must not quietly stop listening to the choice."""
    from cogs import chain_cog, four_twenty_cog
    from cogs.btd6 import stage as btd6
    from cogs.counting import _stage as counting
    from cogs.rps_tournament import _stage as rps
    from cogs.swearjar import stage as swearjar
    from cogs.uwulock import stage as uwulock
    from cogs.xp import stage as xp

    assert set(command_routing.STAGE_FEATURES) == {
        chain_cog.CHAIN_STAGE_NAME,
        four_twenty_cog.FOUR_TWENTY_STAGE_NAME,
        btd6.STAGE_NAME,
        counting.COUNTING_STAGE_NAME,
        rps.RPS_STAGE_NAME,
        swearjar.SWEARJAR_STAGE_NAME,
        uwulock.UWULOCK_STAGE_NAME,
        xp.XP_STAGE_NAME,
    }
