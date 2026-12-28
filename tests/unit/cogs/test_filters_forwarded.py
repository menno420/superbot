"""The filters read a forwarded message (BUG-0045).

Discord sends a forward with an empty ``content``; the words are in its snapshot. The
real matcher, policy and detectors run here. Only Discord and the database are stood in
for.
"""

from __future__ import annotations

import datetime as dt
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import discord
import pytest

from cogs import cleanup_cog
from cogs.automod import listener
from cogs.cleanup import word_filter
from services import (
    automod_service,
    command_routing,
    filter_actions,
    filter_places,
    message_filters,
    own_invites,
    server_logging,
    word_lists,
)
from services.automod_config import AutomodPolicy
from services.history_cleanup import build_history_cleanup_plan
from services.word_lists import WordList
from utils import player_privacy

GUILD = 77


def _snapshot(text: str) -> discord.MessageSnapshot:
    """A snapshot as discord.py makes it from what Discord sends."""
    return discord.MessageSnapshot(
        MagicMock(),
        {
            "type": 0,
            "content": text,
            "embeds": [],
            "attachments": [],
            "timestamp": "2026-12-28T12:00:00+00:00",
            "edited_timestamp": None,
        },
    )


def _message(content: str = "", forwarded: str | None = None, **more) -> SimpleNamespace:
    fields = {
        "id": 555,
        "content": content,
        "message_snapshots": [] if forwarded is None else [_snapshot(forwarded)],
        "guild": SimpleNamespace(id=GUILD),
        "channel": SimpleNamespace(id=1, category_id=2),
        "author": SimpleNamespace(id=5, bot=False, roles=[]),
        "mentions": [],
        "role_mentions": [],
        "mention_everyone": False,
        "embeds": [],
        "attachments": [],
        "created_at": dt.datetime(2026, 12, 28, tzinfo=dt.timezone.utc),
    }
    return SimpleNamespace(**(fields | more))


@pytest.fixture
def server(monkeypatch):
    """The choices of a server, and what was done with a message."""
    has = SimpleNamespace(
        lists=(), rules={}, values={}, staff=False, done=[], policy=AutomodPolicy(enabled=True)
    )

    async def act(_message, **what):
        has.done.append((what["rule"], what["action"]))
        return what["action"] != "staff"

    async def setting(_guild, _feature, _name, default):
        return default

    monkeypatch.setattr(word_lists, "lists_of", AsyncMock(side_effect=lambda _g: has.lists))
    monkeypatch.setattr(command_routing, "get_filter_rules", AsyncMock(side_effect=lambda _g: has.rules))
    monkeypatch.setattr(filter_places, "values_of", AsyncMock(side_effect=lambda _g: has.values))
    monkeypatch.setattr(message_filters, "skips_staff", AsyncMock(side_effect=lambda *_a: has.staff))
    monkeypatch.setattr("services.settings_resolution.resolve_value", setting)
    monkeypatch.setattr(filter_actions, "act", act)
    monkeypatch.setattr(listener, "_emit", AsyncMock())
    monkeypatch.setattr(
        listener.automod_config, "load_policy", AsyncMock(side_effect=lambda _g: has.policy)
    )
    automod_service.default_tracker().reset()
    automod_service.default_duplicate_tracker().reset()
    own_invites.reset_for_tests()
    return has


def _bot() -> SimpleNamespace:
    """A bot with the prefix ``!`` and the commands that may carry a blocked word."""
    leads_to = {"home": GUILD, "away": 2}

    async def fetch_invite(code, **_):
        return SimpleNamespace(guild=SimpleNamespace(id=leads_to[code]))

    names = ("word", "cleanuphistory")
    return SimpleNamespace(
        get_prefix=AsyncMock(return_value="!"),
        get_command=lambda name: SimpleNamespace(name=name) if name in names else None,
        fetch_invite=fetch_invite,
    )


async def _words(message, words=("ending",), strict=False) -> bool:
    return await word_filter.check(_bot(), message, words, strict)


async def _automod(message):
    return await listener.process_message(_bot(), message)


# ── blocked words and word lists ────────────────────────────


async def test_a_blocked_word_in_a_forward_is_removed(server):
    assert await _words(_message(forwarded="the ENDING was sad"))
    assert server.done == [("cleanup.prohibited_words", "remove")]


@pytest.mark.parametrize("strict", [False, True])
async def test_a_forward_is_read_the_way_the_server_reads_a_message(server, strict):
    assert await _words(_message(forwarded="e n d i n g"), strict=strict) is strict


@pytest.mark.parametrize("text", ["", "the bending road", "a picture"])
async def test_an_innocent_forward_stays(server, text):
    assert not await _words(_message(forwarded=text), strict=True) and not server.done


async def test_a_word_list_reads_a_forward_with_the_choices_of_the_channel(server):
    server.lists = (WordList(1, "Spoilers", ("ending",), False, "remove", ""),)
    assert not await _words(_message(forwarded="the ending"), words=())
    server.rules = {("channel", 1): {"filter:list:1": True}}
    server.values = {("channel", 1): {"list:1_action": "warn"}}
    assert await _words(_message(forwarded="the ending"), words=())
    assert server.done == [("cleanup.word_list", "warn")]


async def test_staff_that_are_skipped_may_forward_a_blocked_word(server):
    server.staff = True
    assert not await _words(_message(forwarded="the ending")) and not server.done


@pytest.mark.parametrize("command", ["!word add ending", "!cleanuphistory 50 ending"])
async def test_a_forwarded_command_is_not_a_command(server, command, monkeypatch):
    monkeypatch.setattr(word_filter, "member_has_perms_or_owner", lambda *_a, **_k: True)
    assert not await _words(_message(command))  # typed: it runs, so it may
    assert await _words(_message(forwarded=command))
    assert await _words(_message(command, forwarded="the ending"))


# ── automod ─────────────────────────────────────────────────


async def test_an_invite_in_a_forward_is_removed(server):
    server.policy = AutomodPolicy(enabled=True, invites_enabled=True)
    assert (await _automod(_message(forwarded="come discord.gg/away"))).deleted
    assert server.done[0][0] == "automod.invite_link"


async def test_a_channel_without_the_invite_filter_keeps_the_forward(server):
    server.policy = AutomodPolicy(enabled=True, invites_enabled=True)
    server.rules = {("channel", 1): {"filter:invites": False}}
    assert not (await _automod(_message(forwarded="come discord.gg/away"))).deleted


async def test_a_role_that_is_skipped_may_forward_an_invite(server):
    server.policy = AutomodPolicy(
        enabled=True, invites_enabled=True, exempt_role_ids=frozenset({9})
    )
    author = SimpleNamespace(id=5, bot=False, roles=[SimpleNamespace(id=9)])
    assert not (await _automod(_message(forwarded="discord.gg/away", author=author))).deleted


@pytest.mark.parametrize(("code", "gone"), [("home", False), ("away", True)])
async def test_a_forwarded_link_to_this_server_follows_its_own_choice(server, code, gone):
    server.policy = AutomodPolicy(
        enabled=True, invites_enabled=True, own_invites_enabled=False
    )
    assert (await _automod(_message(forwarded=f"discord.gg/{code}"))).deleted is gone


async def test_a_link_to_this_server_does_not_cover_a_forwarded_one(server):
    server.policy = AutomodPolicy(
        enabled=True, invites_enabled=True, own_invites_enabled=False
    )
    message = _message("discord.gg/home", forwarded="discord.gg/away")
    assert (await _automod(message)).deleted


async def test_capitals_in_a_forward_count(server):
    server.policy = AutomodPolicy(enabled=True, caps_enabled=True)
    assert (await _automod(_message(forwarded="THIS IS ALL VERY LOUD TEXT"))).deleted
    assert server.done[0][0] == "automod.caps"


async def test_the_same_forward_twice_is_not_a_repeated_message(server):
    """Counting was not part of the owner's yes: it stays as it was."""
    server.policy = AutomodPolicy(enabled=True, duplicate_enabled=True, duplicate_count=2)
    for _ in range(3):
        assert not (await _automod(_message(forwarded="hello there"))).deleted


# ── !cleanuphistory ─────────────────────────────────────────


@pytest.mark.parametrize(
    ("mode", "found"),
    [("prohibited", [2]), ("keyword", [2]), ("links", [3]), ("commands", []), ("spam", [])],
)
async def test_history_finds_old_forwards(mode, found):
    messages = [
        _message(forwarded="nothing here", id=1),
        _message(forwarded="The Ending", id=2),
        _message(forwarded="https://example.com", id=3),
        _message(forwarded="!word", id=4),
        _message(forwarded="nothing here", id=5),
    ]

    class Channel:
        async def history(self, *, limit):
            for message in messages[:limit]:
                yield message

    plan = await build_history_cleanup_plan(
        Channel(),
        limit=10,
        mode=mode,
        keyword="ending",
        command_prefixes=["!"],
        prohibited_words=["ending"],
    )
    assert [message.id for message in plan.matched] == found


async def test_the_scan_window_finds_a_forward_by_its_words():
    messages = [_message(forwarded="The Ending", id=1), _message(forwarded="hello", id=2)]

    async def history(*, limit):
        for message in messages[:limit]:
            yield message

    cog = MagicMock(remove_unwanted_message=AsyncMock(return_value=True))
    window = cleanup_cog._ScanHistoryModal(cog)
    window.limit._value, window.keyword._value = "10", "ending"
    interaction = MagicMock()
    interaction.response.is_done = MagicMock(return_value=False)
    interaction.response.defer = AsyncMock()
    interaction.followup.send = AsyncMock()
    interaction.channel.history = history
    await window.on_submit(interaction)
    assert [c.args[0].id for c in cog.remove_unwanted_message.await_args_list] == [1]


# ── the whole way ───────────────────────────────────────────


def _from_discord(forwarded: str) -> discord.Message:
    """A forward as the gateway sends it."""
    author = {"id": "5", "username": "ann", "discriminator": "0", "avatar": None}
    bare = {"content": "", "embeds": [], "attachments": [], "edited_timestamp": None}
    bare["timestamp"] = "2026-12-28T12:00:00+00:00"
    data = bare | {
        "id": "555", "channel_id": "1", "author": author, "type": 0, "tts": False,
        "pinned": False, "mention_everyone": False, "mentions": [], "mention_roles": [],
        "message_reference": {"type": 1, "message_id": "9", "channel_id": "1"},
        "message_snapshots": [{"message": bare | {"type": 0, "content": forwarded}}],
    }
    channel = MagicMock(spec=discord.TextChannel, id=1, category_id=2, guild=MagicMock(id=GUILD))
    message = discord.Message(state=MagicMock(), channel=channel, data=data)
    message.author = MagicMock(spec=discord.Member, id=5, bot=False, roles=[])
    return message


async def test_a_real_forward_goes_through_the_cleanup_stage(server, monkeypatch):
    monkeypatch.setattr(cleanup_cog.db, "get_prohibited_words", AsyncMock(return_value=["ending"]))
    monkeypatch.setattr(cleanup_cog.db, "get_wordfilter_strict", AsyncMock(return_value=False))
    stage = cleanup_cog.CleanupStage(cleanup_cog.Cleanup(_bot()))
    for text, gone in [("the ending", True), ("the bending", False)]:
        message = _from_discord(text)
        assert message.content == ""
        result = await stage.process(SimpleNamespace(message=message))
        assert (result.deleted, result.short_circuit) == (gone, gone)


def test_staff_can_read_in_the_log_what_was_forwarded(monkeypatch):
    message = _from_discord("the ending")
    shown = {f.name: f.value for f in server_logging.format_message_delete_embed(message).fields}
    assert shown["Content"] == "the ending"
    hidden = server_logging.format_message_delete_embed(message, redact=True)
    assert "the ending" not in str(hidden.to_dict())
    # A personal game key is hidden in a forward as in a typed message.
    monkeypatch.setattr(player_privacy, "redact_player_keys", lambda text: f"<{text}>")
    log = server_logging.format_message_delete_embed(message)
    assert "<the ending>" in [f.value for f in log.fields]
