"""The one plain answer to a refused command (core.runtime.refusals)."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import discord
import pytest
from discord import app_commands
from discord.ext import commands

import bot1
from core.runtime import refusals


def _ctx() -> SimpleNamespace:
    return SimpleNamespace(command=None, cog=None, send=AsyncMock())


def _interaction(*, done: bool = False) -> MagicMock:
    interaction = MagicMock()
    interaction.extras = {}
    interaction.type = discord.InteractionType.application_command
    interaction.response.is_done = MagicMock(return_value=done)
    interaction.response.send_message = AsyncMock()
    interaction.followup.send = AsyncMock()
    return interaction


@pytest.mark.parametrize(
    ("error", "words"),
    [
        (commands.MissingPermissions(["manage_guild"]), "**Manage Server**"),
        (app_commands.MissingPermissions(["ban_members"]), "**Ban Members**"),
        (commands.BotMissingPermissions(["manage_roles"]), "I need"),
        (commands.NotOwner(), "runs this bot"),
        (commands.NoPrivateMessage(), "in a server"),
        (commands.CheckFailure("x"), "can't use"),
    ],
)
def test_text_is_plain(error: Exception, words: str) -> None:
    text = refusals.refusal_text(error)
    assert words in text
    assert "_" not in text


@pytest.mark.asyncio
async def test_prefix_refusal_is_answered_once(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(bot1, "reporter", None)
    ctx = _ctx()
    await bot1.on_command_error(ctx, commands.MissingPermissions(["ban_members"]))
    ctx.send.assert_awaited_once()

    answered = _ctx()
    refusals.mark_answered(answered)
    await bot1.on_command_error(answered, commands.CheckFailure("gate"))
    answered.send.assert_not_awaited()


@pytest.mark.asyncio
async def test_slash_refusal_is_private_and_answered_once() -> None:
    error = app_commands.MissingPermissions(["ban_members"])
    interaction = _interaction()
    await bot1.on_app_command_error(interaction, error)
    interaction.response.send_message.assert_awaited_once()
    assert interaction.response.send_message.await_args.kwargs["ephemeral"] is True

    answered = _interaction(done=True)
    refusals.mark_answered(answered)
    await bot1.on_app_command_error(answered, error)
    answered.followup.send.assert_not_awaited()


@pytest.mark.asyncio
async def test_slash_crash_after_defer_uses_followup() -> None:
    interaction = _interaction(done=True)
    await bot1.on_app_command_error(interaction, app_commands.AppCommandError("boom"))
    interaction.followup.send.assert_awaited_once()
