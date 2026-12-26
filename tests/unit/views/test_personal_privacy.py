"""Member-facing privacy boundaries, without a real key or Discord connection."""

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import discord
import pytest

from cogs.utility_cog import UtilityCog
from services import server_logging
from utils.player_privacy import REDACTED_KEY, redact_player_keys
from views.profile import profile_view
from views.rps import solo_play


async def test_public_launcher_never_builds_a_card(monkeypatch):
    render = AsyncMock(return_value=(discord.Embed(title="hidden"), MagicMock(help_nav_card=None)))
    monkeypatch.setattr("views.profile.home.build_home", render)
    ctx = MagicMock(author=MagicMock(id=42), guild=MagicMock(id=9), send=AsyncMock())
    await UtilityCog.myprofile.callback(None, ctx)
    render.assert_not_awaited()
    assert set(ctx.send.await_args.kwargs) == {"view"}
    view = ctx.send.await_args.kwargs["view"]
    interaction = MagicMock(id=11, guild_id=9, user=MagicMock(id=32))
    interaction.response.send_message = AsyncMock()
    interaction.response.is_done.return_value = False
    interaction.edit_original_response = AsyncMock()
    interaction.response.defer = AsyncMock()
    for member, guild in [(32, 9), (42, 8)]:
        interaction.user.id, interaction.guild_id = member, guild
        await view.open_button.callback(interaction)
        assert interaction.response.send_message.await_args.kwargs["ephemeral"]
        render.assert_not_awaited()
    interaction.guild_id = 9
    await view.open_button.callback(interaction)
    interaction.response.defer.assert_awaited_once_with(ephemeral=True, thinking=True)
    render.assert_awaited_once_with(interaction)
    assert interaction.edit_original_response.await_args.kwargs["embed"].title == "hidden"
    interaction.response.is_done.return_value = True
    await view.open_button.callback(interaction)
    assert render.await_count == 1


@pytest.mark.parametrize("move", ["rock", "paper", "scissors"])
async def test_free_round_shows_outcome_without_wallet(monkeypatch, move):
    edit = AsyncMock()
    monkeypatch.setattr(solo_play, "safe_edit", edit)
    monkeypatch.setattr(solo_play, "safe_defer", AsyncMock(return_value=True))
    monkeypatch.setattr(solo_play.random, "choice", lambda moves: "rock")
    monkeypatch.setattr(solo_play.economy_service, "credit", AsyncMock(return_value=987654))
    read = AsyncMock(return_value=987654)
    monkeypatch.setattr(solo_play.global_db, "get_coins", read)
    view = solo_play._RpsView(MagicMock(id=4), 1, 0)
    await view._play(MagicMock(), move)
    await view._play(MagicMock(), move)
    read.assert_not_awaited()
    assert edit.await_count == 1
    text = edit.await_args.kwargs["embed"].description
    assert "987654" not in text and "Balance" not in text and "Bot:" in text


def test_key_redaction_precedes_log_truncation():
    fake = "OaK_" + "synthetic" * 4
    assert redact_player_keys(fake) == REDACTED_KEY
    msg = MagicMock(content="before " + fake, attachments=[SimpleNamespace(filename=fake)])
    msg.author.id = 42
    msg.author.display_name = "Test"
    msg.channel.mention = "#qa"
    msg.jump_url = "https://discord.com/"
    for embed in (
        server_logging.format_message_delete_embed(msg),
        server_logging.format_message_edit_embed(msg, msg),
    ):
        assert fake not in str(embed.to_dict())
        assert REDACTED_KEY in str(embed.to_dict())
