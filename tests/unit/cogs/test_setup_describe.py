"""``/setup-describe``: a preview first, or the name rules when no AI would answer."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import discord
import pytest

from cogs.setup._describe_entry import open_describe_from_slash
from services.guild_snapshot import GuildSnapshot
from views.setup.ai_review.main_panel import AIReviewPanelView
from views.setup.ai_review.preview import NAMES_ONLY, AskAIPreviewView


def _interaction():
    interaction = MagicMock(spec=discord.Interaction)
    interaction.user = MagicMock(spec=discord.Member, id=7)
    interaction.guild = SimpleNamespace(id=1)
    interaction.response = MagicMock(
        defer=AsyncMock(), send_message=AsyncMock(), is_done=MagicMock(return_value=False)
    )
    interaction.followup.send = AsyncMock(return_value=MagicMock())
    return interaction


@pytest.mark.asyncio
@pytest.mark.parametrize("ai", [True, False])
async def test_nothing_is_sent_by_the_command_itself(ai):
    interaction = _interaction()
    snapshot = GuildSnapshot(guild_id=1, guild_name="T", owner_id=9)
    ask = AsyncMock()
    with (
        patch("services.guild_snapshot.collect", AsyncMock(return_value=snapshot)),
        patch("services.setup_natural_language_advisor.can_ask", AsyncMock(return_value=ai)),
        patch("services.setup_natural_language_advisor.suggest_from_approved", ask),
        patch("services.ai_gateway.get_default_gateway", side_effect=AssertionError),
    ):
        await open_describe_from_slash(interaction, "We play Bloons")
    ask.assert_not_awaited()
    sent = interaction.followup.send.await_args.kwargs
    assert sent["ephemeral"] is True
    assert isinstance(sent["view"], AskAIPreviewView if ai else AIReviewPanelView)
    assert sent["content"] == ("" if ai else NAMES_ONLY)


@pytest.mark.asyncio
async def test_a_server_that_can_not_be_read_is_said():
    interaction = _interaction()
    with patch("services.guild_snapshot.collect", AsyncMock(side_effect=RuntimeError)):
        await open_describe_from_slash(interaction, "We play Bloons")
    assert "Nothing was sent" in interaction.followup.send.await_args.args[0]
