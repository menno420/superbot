"""Normalize discord.py's prefix, hybrid and native app-command terminals."""

from __future__ import annotations

from typing import Any

import discord
from discord import app_commands
from discord.ext import commands

from core.runtime import usage


def slash(interaction: Any, outcome: usage.Outcome, command: Any = None) -> None:
    if getattr(interaction, "type", None) is discord.InteractionType.autocomplete:
        return
    command = command or getattr(interaction, "command", None)
    usage.record(
        "command",
        getattr(command, "qualified_name", None) or "unknown",
        outcome,
        scope=usage.discord_scope(
            getattr(interaction, "id", None), getattr(interaction, "guild_id", None)
        ),
        unique=True,
    )


def failure(error: Exception) -> usage.Outcome:
    if isinstance(error, (commands.CommandOnCooldown, app_commands.CommandOnCooldown)):
        return "limited"
    if isinstance(error, (commands.CheckFailure, app_commands.CheckFailure)):
        return "denied"
    return "error"


def prefix(ctx: Any, error: Exception | None = None) -> None:
    if ctx.command is None or isinstance(error, commands.CommandNotFound):
        # Unresolved tokens may be re-dispatched by the fuzzy resolver.
        return
    interaction = getattr(ctx, "interaction", None)
    if interaction is not None:
        # Hybrid success also gets app_command_completion. Its errors travel
        # through Command.dispatch_error and suppress app completion.
        if error is not None:
            slash(interaction, failure(error), ctx.command)
        return
    scope = usage.discord_scope(
        getattr(ctx.message, "id", None), getattr(ctx.guild, "id", None)
    )
    usage.record(
        "command",
        ctx.command.qualified_name,
        failure(error) if error else "ok",
        scope=scope,
        unique=True,
        started=getattr(ctx, "_cmd_start", None),
    )
