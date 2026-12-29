"""Public game starts must check the actual destination before reserving a game."""

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import discord
import pytest

from services.adventure_service import AdventureError
from services.quiz_service import QuizError
from views.adventure import menu
from views.quiz.group import GroupQuiz
from views.quiz.trivia import Trivia


@pytest.mark.parametrize(
    ("problem", "reason"),
    [
        ("archived", "open thread"),
        ("locked", "open thread"),
        ("private", "membership"),
        ("parent", "verify access"),
        ("unavailable", "unavailable"),
        ("me", "unavailable"),
        ("send", "Send Messages in Threads"),
        ("embed", "Embed Links"),
        ("another", "this server"),
    ],
)
async def test_game_posts_refuse_and_recover_before_reserving(monkeypatch, problem, reason):
    effective = discord.Permissions.all()
    effective.administrator = False
    effective.send_messages_in_threads = problem != "send"
    effective.embed_links = problem != "embed"
    me = SimpleNamespace(guild_permissions=effective)
    guild = SimpleNamespace(id=1, me=None if problem == "me" else me, unavailable=problem == "unavailable")
    channel = MagicMock(spec=discord.Thread)
    channel.id = 12
    channel.guild = guild if problem != "another" else SimpleNamespace(id=3)
    channel.archived = problem == "archived"
    channel.locked = problem == "locked"
    channel.is_private.return_value = problem == "private"
    channel.me = None
    if problem == "parent":
        channel.permissions_for.side_effect = discord.ClientException("no parent")
    channel.permissions_for.return_value = effective
    host = MagicMock(id=42)
    monkeypatch.setattr(menu, "is_staff", lambda _: True)
    monkeypatch.setattr(menu.command_reach, "public_refusal", AsyncMock(return_value=None))
    opening = AsyncMock(side_effect=AssertionError("premature reservation"))
    monkeypatch.setattr(menu.service, "open_lobby", opening)
    with pytest.raises(AdventureError, match=reason):
        await menu.post_lobby(guild, channel, host, story="aethermoor", level=2, pace="live")
    opening.assert_not_awaited()
    monkeypatch.setattr("views.quiz.trivia.tasks.spawn", lambda _name, coro: coro.close())
    trivia = Trivia({}, channel, guild, host, "mixed")
    start = AsyncMock()
    monkeypatch.setattr(trivia, "_post", start)
    with pytest.raises(QuizError, match=reason):
        await trivia.post()
    assert not trivia.running
    start.assert_not_awaited()
    quiz = SimpleNamespace(channel=channel, guild=guild, cog=SimpleNamespace(quizzes={}))
    with pytest.raises(QuizError, match=reason):
        GroupQuiz._check_place(quiz)

    channel.permissions_for.side_effect = None
    channel.guild = guild
    guild.me, guild.unavailable = me, False
    channel.archived = channel.locked = False
    channel.me = object()
    effective.embed_links = effective.send_messages_in_threads = True
    GroupQuiz._check_place(quiz)
    await trivia.post()
    start.assert_awaited_once()


@pytest.mark.parametrize("kind", [discord.ForumChannel, discord.VoiceChannel, discord.StageChannel])
def test_forum_parent_needs_a_post_but_voice_and_stage_allow_cards(kind):
    from services.setup_capabilities import embed_post_problem

    allowed = discord.Permissions.all()
    allowed.administrator = allowed.attach_files = False
    guild = SimpleNamespace(id=1, me=SimpleNamespace(guild_permissions=allowed))
    channel = MagicMock(spec=kind)
    channel.guild = guild
    channel.permissions_for.return_value = allowed
    result = embed_post_problem(guild, channel)
    if kind is discord.ForumChannel:
        assert "forum post" in result
    else:
        assert result is None
