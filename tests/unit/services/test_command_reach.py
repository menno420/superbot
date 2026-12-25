"""Staff commands and private answers work where commands are off (owner, 2026-12-25)."""

from __future__ import annotations

import ast
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import discord
import pytest

from cogs.bootstrap_access_cog import BootstrapAccessCog
from core.runtime import guild_config
from core.runtime.permission_checks import perms_or_owner
from governance import GovernanceContext
from services import command_reach, command_routing
from utils.guild_config_accessors import CommandAccessPolicySnapshot

GUILD, CHAT, MINE = 1, 10, 11


@pytest.fixture(autouse=True)
def _nobody_owns_the_bot(monkeypatch):
    guild_config._reset_for_tests()
    monkeypatch.setattr(
        command_reach,
        "resolve_member_tier",
        AsyncMock(
            side_effect=lambda c: (
                "moderator" if c.member.guild_permissions.kick_members else "user"
            )
        ),
    )
    monkeypatch.setattr(
        command_reach,
        "get_visible_subsystems",
        AsyncMock(return_value=set(command_reach.SUBSYSTEMS)),
    )
    yield
    guild_config._reset_for_tests()


def _policy(monkeypatch, mode=None, *channels, off=()):
    monkeypatch.setattr(
        "utils.guild_config_accessors.get_command_access_policy",
        AsyncMock(
            return_value=CommandAccessPolicySnapshot(
                mode=mode, allowed_channels=frozenset(channels)
            )
        ),
    )
    rows = [
        {"scope_type": scope, "scope_id": place, "cog_name": name, "enabled": False}
        for scope, place, name in off
    ]
    monkeypatch.setattr(
        command_routing.db, "list_for_guild", AsyncMock(return_value=rows)
    )


def _guild():
    guild = MagicMock(spec=discord.Guild, id=GUILD, owner_id=99)
    guild.get_channel.return_value = None
    return guild


def _member(guild, **perms):
    return SimpleNamespace(
        id=5, guild=guild, roles=[], guild_permissions=discord.Permissions(**perms)
    )


def _command(name, *checks):
    return SimpleNamespace(
        name=name, qualified_name=name, cog=None, checks=list(checks), parent=None
    )


def _check(**perms):
    return perms_or_owner(**perms)(lambda ctx: None).__commands_checks__[0]


async def _typed(command, **perms):
    guild = _guild()
    ctx = SimpleNamespace(
        guild=guild,
        channel=SimpleNamespace(id=CHAT, category_id=None, guild=guild),
        author=_member(guild, **perms),
        command=command,
        invoked_with=command.name,
        bot=SimpleNamespace(is_owner=AsyncMock(return_value=False)),
        send=AsyncMock(),
    )
    return await BootstrapAccessCog(MagicMock())._channel_guard(ctx), ctx


async def _slash(name):
    guild = _guild()
    interaction = SimpleNamespace(
        type=discord.InteractionType.application_command,
        id=1,
        guild_id=GUILD,
        guild=guild,
        channel=SimpleNamespace(id=CHAT, category_id=None, guild=guild),
        user=_member(guild),
        command=_command(name),
        client=SimpleNamespace(is_owner=AsyncMock(return_value=False)),
        extras={},
        message=None,
        response=SimpleNamespace(
            is_done=lambda: False, send_message=AsyncMock(), defer=AsyncMock()
        ),
    )
    return await BootstrapAccessCog(MagicMock())._slash_decision(
        interaction
    ), interaction


@pytest.mark.asyncio
@pytest.mark.parametrize("mode", ["selected_channels", "disabled_except_bootstrap"])
async def test_staff_commands_work_everywhere_for_staff_only(monkeypatch, mode):
    _policy(monkeypatch, mode, MINE)
    warn = _command("warn")
    allowed, ctx = await _typed(warn, kick_members=True)
    assert allowed
    # The gate that runs later must come to the same answer.
    assert GovernanceContext.from_ctx(ctx).channel_id is None
    assert not (await _typed(warn))[0]


@pytest.mark.asyncio
async def test_a_staff_command_of_a_game_asks_for_its_own_permission(monkeypatch):
    _policy(monkeypatch, off=[("channel", CHAT, "quiz")])
    command = _command("quizadmin", _check(manage_guild=True))
    assert (await _typed(command, manage_guild=True))[0]
    assert not (await _typed(command, kick_members=True))[0]
    # An ordinary command of the same feature stays off, for staff too.
    assert not (await _typed(_command("quiz"), administrator=True))[0]


@pytest.mark.asyncio
async def test_a_private_answer_works_where_commands_are_off(monkeypatch):
    _policy(monkeypatch, "selected_channels", MINE, off=[("channel", CHAT, "karma")])
    allowed, interaction = await _slash("karma")
    assert allowed
    assert not command_reach.answers_privately(interaction)  # it always does already
    assert not (await _slash("community"))[0]


@pytest.mark.asyncio
@pytest.mark.parametrize("name", sorted(command_reach.PRIVATE_WHERE_OFF))
async def test_a_public_answer_turns_private_only_where_commands_are_off(
    monkeypatch, name
):
    _policy(monkeypatch, "selected_channels", MINE)
    allowed, interaction = await _slash(name)
    assert allowed and command_reach.answers_privately(interaction)
    _policy(monkeypatch)
    guild_config._reset_for_tests()
    allowed, interaction = await _slash(name)
    assert allowed and not command_reach.answers_privately(interaction)


@pytest.mark.asyncio
async def test_off_for_the_whole_server_stays_off(monkeypatch):
    _policy(monkeypatch, off=[("guild", None, "karma")])
    assert not (await _slash("karma"))[0]
    _policy(monkeypatch, "disabled_except_bootstrap")
    guild_config._reset_for_tests()
    assert not (await _slash("karma"))[0]


@pytest.mark.asyncio
async def test_a_private_menu_posts_nothing_where_it_is_off(monkeypatch):
    guild = _guild()
    chat = SimpleNamespace(id=CHAT, category_id=None, guild=guild)
    _policy(monkeypatch, off=[("channel", CHAT, "deathmatch")])
    text = await command_reach.public_refusal("deathmatch", chat, _member(guild))
    assert text is not None and text.startswith("Everybody would see this.")
    assert await command_reach.public_refusal("quiz", chat, _member(guild)) is None


@pytest.mark.asyncio
async def test_the_older_channel_panel_counts_too(monkeypatch):
    """Hidden there: no public post, and a public answer turns private."""
    _policy(monkeypatch)
    everything = set(command_reach.SUBSYSTEMS)

    async def visible(where):
        assert where.channel_id == CHAT  # the real channel, not the whole server
        return everything - {"deathmatch", "leaderboard"}

    monkeypatch.setattr(command_reach, "get_visible_subsystems", visible)
    guild = _guild()
    chat = SimpleNamespace(id=CHAT, category_id=None, guild=guild)
    text = await command_reach.public_refusal("deathmatch", chat, _member(guild))
    assert text == "Everybody would see this. This is switched off in this channel."
    assert await command_reach.public_refusal("quiz", chat, _member(guild)) is None
    allowed, interaction = await _slash("leaderboard")
    assert allowed and command_reach.answers_privately(interaction)


def test_a_press_in_a_private_message_counts_only_the_whole_server():
    def press(private):
        flags = SimpleNamespace(ephemeral=private)
        return SimpleNamespace(
            guild_id=GUILD,
            channel=SimpleNamespace(id=CHAT, category_id=3),
            user=SimpleNamespace(roles=[]),
            message=SimpleNamespace(flags=flags),
            extras={},
        )

    assert GovernanceContext.from_interaction(press(True)).channel_id is None
    assert GovernanceContext.from_interaction(press(False)).channel_id == CHAT


def _slash_functions():
    """Every slash command of the bot with the source of its function."""
    for file in Path("disbot/cogs").rglob("*.py"):
        text = file.read_text()
        for node in ast.walk(ast.parse(text)):
            if not isinstance(node, ast.AsyncFunctionDef):
                continue
            for made_by in node.decorator_list:
                if (
                    isinstance(made_by, ast.Call)
                    and ast.unparse(made_by.func) == "app_commands.command"
                ):
                    name = next(k.value for k in made_by.keywords if k.arg == "name")
                    yield ast.literal_eval(name), node


def test_the_private_commands_really_answer_privately():
    """A command that starts answering in public must leave the list."""
    found = {}
    for name, node in _slash_functions():
        if name in command_reach.PRIVATE:
            found[name] = [
                next(
                    (
                        ast.unparse(k.value)
                        for k in call.keywords
                        if k.arg == "ephemeral"
                    ),
                    None,
                )
                for call in ast.walk(node)
                if isinstance(call, ast.Call)
                and ast.unparse(call.func).endswith(
                    ("send_message", "followup.send", "safe_followup", "safe_defer")
                )
            ]
        if name in command_reach.PRIVATE_WHERE_OFF:
            assert "answers_privately" in ast.unparse(node), name
    assert set(found) == command_reach.PRIVATE
    # myprofile answers through its page, which has its own test.
    assert {n for n, answers in found.items() if set(answers) != {"True"}} == {
        "myprofile"
    }
