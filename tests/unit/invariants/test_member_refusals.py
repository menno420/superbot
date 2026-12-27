"""Whole-bot check: what an ordinary member meets at every command.

Found by using the bot as a member (2026-12-23), while every other test was green:

* nearly 200 staff commands refused a member without any answer;
* ``default_permissions`` on a command *inside* a ``/`` group does nothing in
  Discord, so commands marked staff-only that way were open to everybody.

Runs in a fresh process for the reason given in ``test_cog_load_smoke``.
"""

from __future__ import annotations

import json
import pathlib
import subprocess
import sys

import pytest

_REPO_ROOT = pathlib.Path(__file__).resolve().parents[3]

_PROBE = r"""
import asyncio, json, os, sys
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock
sys.path.insert(0, os.path.join(sys.argv[1], "disbot"))
import discord
from discord import app_commands
from discord.ext import commands, tasks
import config
from core.runtime import tasks as runtime_tasks

tasks.Loop.start = lambda self, *a, **k: self

def _no_spawn(name, coro, *a, **k):
    coro.close()
    fut = asyncio.get_event_loop().create_future()
    fut.set_result(None)
    return fut

runtime_tasks.spawn = _no_spawn
import bot1
bot1.reporter = None
bot = bot1.bot


def fake_ctx(command):
    nobody = discord.Permissions.none()
    author = SimpleNamespace(id=1, guild_permissions=nobody, roles=[])
    guild = SimpleNamespace(id=2, owner_id=9, me=author)
    return SimpleNamespace(
        author=author, guild=guild, bot=bot, cog=command.cog, command=command,
        channel=SimpleNamespace(id=3, guild=guild), send=AsyncMock(),
        message=SimpleNamespace(content=""), prefix="!", invoked_with="x",
        permissions=nobody, bot_permissions=discord.Permissions.all(),
    )


async def refusal(command, ctx):
    for part in [command, *command.parents]:
        for check in part.checks:
            try:
                allowed = check(ctx)
                if asyncio.iscoroutine(allowed):
                    allowed = await allowed
            except commands.CheckFailure as exc:
                return exc
            if not allowed:
                return commands.CheckFailure("refused")
    return None


async def main():
    bot.is_owner = AsyncMock(return_value=False)
    for ext in config.INITIAL_EXTENSIONS:
        await bot.load_extension(ext)
    from core.runtime import ui_permissions
    ui_permissions.can_execute_ctx = AsyncMock(return_value=False)

    out = {"refused": 0, "wrong_answers": {}, "vague": [], "dead_marks": []}
    out["double_answers"] = []
    for command in bot.walk_commands():
        ctx = fake_ctx(command)
        error = await refusal(command, ctx)
        if error is None:
            error = commands.MissingPermissions(["manage_guild"])
        else:
            out["refused"] += 1
            if type(error) is commands.CheckFailure:
                out["vague"].append(command.qualified_name)
        # What discord.py does: the command's own handler, then the global one.
        if command.has_error_handler():
            args = (command.cog,) if command.cog else ()
            try:
                await command.on_error(*args, ctx, error)
            except commands.CheckFailure:
                pass
        await bot1.on_command_error(ctx, error)
        if ctx.send.await_count != 1:
            out["wrong_answers"][command.qualified_name] = ctx.send.await_count

        # A typing mistake runs through the same two handlers.
        if command.has_error_handler():
            ctx = fake_ctx(command)
            error = commands.BadArgument("x")
            await command.on_error(*args, ctx, error)
            await bot1.on_command_error(ctx, error)
            if ctx.send.await_count != 1:
                out["double_answers"].append(command.qualified_name)

    for command in bot.tree.walk_commands():
        if command.parent is not None and command.default_permissions is not None:
            if command.default_permissions != command.root_parent.default_permissions:
                out["dead_marks"].append(command.qualified_name)

    print("RESULT" + json.dumps(out))


asyncio.run(main())
"""


@pytest.fixture(scope="module")
def probe() -> dict:
    proc = subprocess.run(
        [sys.executable, "-c", _PROBE, str(_REPO_ROOT)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=240,
    )
    lines = [ln for ln in proc.stdout.splitlines() if ln.startswith("RESULT")]
    assert lines, f"probe failed:\n{proc.stdout[-2000:]}\n{proc.stderr[-4000:]}"
    return json.loads(lines[0][len("RESULT") :])


def test_every_refused_command_gets_exactly_one_answer(probe: dict) -> None:
    assert probe["refused"] > 150, "the probe no longer reaches the staff commands"
    assert probe["wrong_answers"] == {}


def test_a_typing_mistake_gets_one_answer(probe: dict) -> None:
    """A command's own ``.error`` handler runs *before* the general one, not instead."""
    assert probe["double_answers"] == []


def test_a_refusal_says_what_is_missing(probe: dict) -> None:
    """A check that only returns False leaves the member with "you can't".

    Raise ``MissingPermissions`` (or ``NoPrivateMessage``, ``NotOwner``) instead.
    """
    assert probe["vague"] == []


def test_no_staff_mark_on_a_command_inside_a_group(probe: dict) -> None:
    """Discord ignores it there. Use ``app_perms_or_owner`` on the command."""
    assert probe["dead_marks"] == []
