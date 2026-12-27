"""The word filter reads commands too, refuses "*", and only says what it did."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import discord
import pytest
from discord.ext import commands

from cogs.cleanup_cog import Cleanup, CleanupStage, _AddWordModal
from services import prohibited_words_service
from utils.text_obfuscation import compile_word_pattern


def _bot(prefix: str = "!") -> commands.Bot:
    bot = commands.Bot(
        prefix, intents=discord.Intents.none(), case_insensitive=True, help_command=None
    )

    async def anything(ctx):
        """A command."""

    for name in ("rob", "word", "cleanuphistory"):
        bot.add_command(commands.Command(anything, name=name))
    return bot


def _cog(bot=None) -> Cleanup:
    cog = Cleanup(bot or _bot())
    cog._word_cache = {99: ["badword"]}
    cog._pattern_cache = {99: [compile_word_pattern("badword")]}
    cog._strict_cache = {99: False}
    return cog


def _message(content: str, **perms: bool) -> MagicMock:
    msg = MagicMock(content=content, id=5)
    msg.guild.id = 99
    msg.author.bot = False
    msg.author.id = 42
    msg.author.guild_permissions = discord.Permissions(**perms)
    msg.channel.send = AsyncMock()
    return msg


async def _removed(cog: Cleanup, message) -> bool:
    policy = SimpleNamespace(allowed=True, cleanup=SimpleNamespace(delete_message=False))
    with (
        patch("cogs.cleanup_cog.moderation_service.auto_delete", AsyncMock(return_value=True)) as delete,
        patch.object(cog, "_delete_if_command_blocked", AsyncMock(return_value=False)),
        patch("cogs.cleanup_cog.command_reach.reach_of", AsyncMock(return_value=None)),
        patch(
            "cogs.cleanup_cog.governance_service.resolve_command_policy",
            AsyncMock(return_value=policy),
        ),
    ):
        handled = await cog.remove_unwanted_message(message)
        assert handled is (delete.await_count > 0)
    return handled


@pytest.mark.parametrize(
    "content",
    [
        "badword",
        "!badword",
        "!x badword",
        "?x badword",
        "?rob badword",
        "! rob badword",
        "!rob badword",
        "!ROB @someone BadWord",
        "!word add badword",
        "!word remove badword",
        "!cleanuphistory 9 keyword badword",
    ],
)
async def test_a_member_cannot_hide_a_banned_word_in_a_command(content):
    assert await _removed(_cog(), _message(content)) is True


@pytest.mark.parametrize(
    ("content", "perms", "removed"),
    [
        ("!word add badword", {"administrator": True}, False),
        ("!word remove badword", {"administrator": True}, False),
        ("!word list badword", {"administrator": True}, True),
        ("!word add badword", {"manage_messages": True}, True),
        ("!cleanuphistory 9 keyword badword", {"manage_messages": True}, False),
        ("!rob badword", {"administrator": True}, True),
        ("!rob someone", {}, False),
    ],
)
async def test_only_the_two_commands_that_need_the_word_are_exempt(content, perms, removed):
    assert await _removed(_cog(), _message(content, **perms)) is removed


async def test_the_command_name_itself_is_not_judged():
    cog = _cog()
    cog._pattern_cache[99] = [compile_word_pattern("rob")]
    assert await _removed(cog, _message("!rob someone")) is False
    assert await _removed(cog, _message("rob someone")) is True


async def test_the_bots_real_prefix_counts():
    cog = _cog(_bot("$"))
    admin = {"administrator": True}
    assert await _removed(cog, _message("$word add badword", **admin)) is False
    assert await _removed(cog, _message("!word add badword", **admin)) is True


async def test_a_refused_command_is_still_read():
    """The policy answer used to end the check before any word was looked at."""
    cog = _cog()
    policy = SimpleNamespace(allowed=False, cleanup=SimpleNamespace(delete_message=False))
    with (
        patch("cogs.cleanup_cog.moderation_service.auto_delete", AsyncMock(return_value=True)) as delete,
        patch(
            "cogs.cleanup_cog.governance_service.resolve_command_policy",
            AsyncMock(return_value=policy),
        ),
        patch.object(cog, "_delete_if_command_blocked", AsyncMock(return_value=False)),
        patch("cogs.cleanup_cog.command_reach.reach_of", AsyncMock(return_value=None)),
    ):
        assert await cog.remove_unwanted_message(_message("!rob badword")) is True
    assert delete.await_args.kwargs["rule"] == "cleanup.prohibited_words"


async def test_an_edit_into_a_command_with_a_banned_word_is_removed():
    payload = SimpleNamespace(
        guild_id=99, message=_message("!x badword"), cached_message=_message("hello")
    )
    with patch(
        "cogs.cleanup_cog.moderation_service.auto_delete", AsyncMock(return_value=True)
    ) as delete:
        await CleanupStage(_cog()).process_edit(SimpleNamespace(message=payload.message))
    delete.assert_awaited_once()


async def test_a_message_that_could_not_be_deleted_gets_no_notice():
    message = _message("badword")
    message.delete = AsyncMock(side_effect=discord.Forbidden(MagicMock(status=403), "no"))
    assert await _cog().remove_unwanted_message(message) is False
    message.channel.send.assert_not_awaited()


@pytest.mark.parametrize("word", ["*", "", "**", " *", "a*", "a *"])
async def test_a_word_that_matches_everything_is_refused(word):
    with patch.object(prohibited_words_service.db, "add_prohibited_word", AsyncMock()) as add:
        with pytest.raises(prohibited_words_service.WordTooBroadError):
            await prohibited_words_service.add_prohibited_word(1, word, actor_id=2)
        add.assert_not_awaited()

        modal = _AddWordModal(_cog())
        modal.word_input._value = word
        interaction = MagicMock(guild_id=99)
        interaction.user.guild_permissions = discord.Permissions(administrator=True)
        interaction.response.send_message = AsyncMock()
        await modal.on_submit(interaction)
    assert "nearly every message" in interaction.response.send_message.await_args.args[0]


@pytest.mark.parametrize("word", ["k", "ab*", "word"])
async def test_ordinary_words_are_still_accepted(word):
    with (
        patch.object(
            prohibited_words_service.db, "add_prohibited_word", AsyncMock(return_value=True)
        ),
        patch.object(prohibited_words_service, "emit_audit_action", AsyncMock()),
    ):
        assert await prohibited_words_service.add_prohibited_word(1, word, actor_id=2)


@pytest.mark.parametrize("stored", ["*", "", " *"])
def test_a_stored_star_matches_nothing(stored):
    assert compile_word_pattern(stored).search("hello there friend") is None
    assert compile_word_pattern("fr*").search("hello there friend")
