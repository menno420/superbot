"""The relay never loses, doubles or resurrects a message, and keeps a reply."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import discord
import pytest

from cogs.uwulock import relay as relay_mod
from cogs.uwulock.lock_words import read_lock_words
from services import message_repost, uwulock_service
from services.uwulock_service import SERVER_USER_ID
from utils.speech_engine import MAX_MESSAGE_LEN
from views.uwulock.panel import (
    SAMPLE,
    SpeechPanelView,
    TryModal,
    build_speech_embed,
    build_try_embed,
)

# ruff: noqa: S101


@pytest.fixture(autouse=True)
def _clean():
    uwulock_service._reset_for_tests()
    yield
    uwulock_service._reset_for_tests()


def _message(content="Hello my friend, how are you?", **over):
    perms = SimpleNamespace(manage_webhooks=True, manage_messages=True)
    channel = MagicMock(spec=discord.TextChannel, id=4)
    channel.permissions_for = MagicMock(return_value=perms)
    base = {
        "id": 900,
        "content": content,
        "attachments": [],
        "stickers": [],
        "poll": None,
        "reference": None,
        "message_snapshots": [],
        "guild": SimpleNamespace(id=1, me=object()),
        "channel": channel,
        "author": SimpleNamespace(
            id=2, display_name="Ann", display_avatar=SimpleNamespace(url="u")
        ),
        "delete": AsyncMock(),
    }
    return SimpleNamespace(**{**base, **over})


async def _relay(message, style="pirate"):
    repost = MagicMock(id=901, delete=AsyncMock())
    hook = MagicMock(send=AsyncMock(return_value=repost))
    cache = message_repost.WebhookCache()
    cache.get = AsyncMock(return_value=hook)
    result = await relay_mod.relay_message(message, cache, 99, style)
    return result, hook, repost


@pytest.mark.asyncio
@pytest.mark.parametrize("error", [discord.Forbidden, discord.NotFound])
async def test_the_repost_is_taken_back_when_the_original_was_not_ours(error):
    """Forbidden left two copies; NotFound brought back what Ann had deleted."""
    message = _message(delete=AsyncMock(side_effect=error(MagicMock(status=1), "x")))
    result, hook, repost = await _relay(message)
    assert result is None
    assert hook.send.await_args.kwargs["wait"] is True
    repost.delete.assert_awaited_once()
    assert not message_repost.was_reposted(900)


def _reply(name="Bob [mod](x)", *, gone=False):
    answered = MagicMock(spec=discord.Message)
    answered.author = SimpleNamespace(display_name=name)
    return SimpleNamespace(
        message_id=77,
        jump_url="https://discord.com/channels/1/4/77",
        resolved=None if gone else answered,
    )


@pytest.mark.asyncio
async def test_a_reply_still_shows_what_it_answers():
    result, hook, _ = await _relay(_message(reference=_reply()))
    sent = hook.send.await_args.kwargs
    first, rest = sent["content"].split("\n", 1)
    assert first == "-# ↪ [Bob modx](https://discord.com/channels/1/4/77)"
    assert rest == result[0]  # the recap never quotes the link line
    assert sent["allowed_mentions"].replied_user is False

    _, hook, _ = await _relay(_message(reference=_reply(gone=True)))
    assert "[a message]" in hook.send.await_args.kwargs["content"]


@pytest.mark.asyncio
async def test_a_reply_that_no_longer_fits_is_left_as_written():
    text = "ok friend " + "x" * (MAX_MESSAGE_LEN - 30)
    message = _message(text, reference=_reply())
    result, hook, _ = await _relay(message)
    assert result is None
    hook.send.assert_not_awaited()
    message.delete.assert_not_awaited()


def test_a_forwarded_message_is_left_alone():
    assert relay_mod.relay_text(_message(message_snapshots=[object()])) is None


# --- typed words --------------------------------------------------------------


@pytest.mark.parametrize(
    ("words", "read"),
    [
        ((), (None, None)),
        (("10", "pirate"), (10, "pirate")),
        (("pirate", "10"), (10, "pirate")),  # this once dropped the 10
        (("Pirate",), (None, "pirate")),
        (("10m",), (10, None)),
        (("2h", "uwu"), (120, "uwu")),
        (("10", "minutes", "gangster"), (10, "gangster")),
        (("10", "pig", "latin"), (10, "piglatin")),
        (("Pig-Latin", "10"), (10, "piglatin")),
        (("piglatin",), (None, "piglatin")),
    ],
)
def test_length_and_style_in_any_order(words, read):
    assert read_lock_words(words) == read


@pytest.mark.parametrize(
    "words",
    [("10", "20"), ("pirate", "uwu"), ("klingon",), ("-5",), ("1.5",), ("minutes",),
     ("10", "pirate", "please"), ("٥",)],
)
def test_words_that_are_not_understood_are_refused(words):
    with pytest.raises(ValueError, match=r"Give one|don't understand"):
        read_lock_words(words)


# --- the panel ----------------------------------------------------------------


def _member(user_id=5, **perms):
    return SimpleNamespace(id=user_id, guild_permissions=discord.Permissions(**perms))


def _lock(user_id):
    return SimpleNamespace(
        user_id=user_id,
        style="pirate",
        message_count=3,
        unlock_at=SimpleNamespace(timestamp=lambda: 1.0),
    )


def _panel(member, stop=None):
    guild = SimpleNamespace(get_member=lambda _id: SimpleNamespace(display_name="Ann"))
    running = [_lock(SERVER_USER_ID), _lock(2)]
    return SpeechPanelView(member, guild, running, stop or AsyncMock(), AsyncMock(return_value=(discord.Embed(), None)))


def _labels(view):
    return [getattr(c, "label", None) for c in view.children]


def _stoppable(view):
    select = next((c for c in view.children if isinstance(c, discord.ui.Select)), None)
    return [o.label for o in select.options] if select else []


def test_everyone_can_try_only_staff_can_stop():
    member = _panel(_member())
    assert "Try a style" in _labels(member)
    assert "Settings" not in _labels(member)
    assert _stoppable(member) == []
    staff = _panel(_member(manage_messages=True))
    assert _stoppable(staff) == ["Ann"]
    assert "End the server lock" not in _labels(staff)  # needs Manage Server too
    admin = _panel(
        # discord.py reports every permission for an administrator
        SimpleNamespace(id=5, guild_permissions=discord.Permissions.all())
    )
    assert _stoppable(admin) == ["Ann"]
    assert "End the server lock" in _labels(admin)
    assert "Settings" in _labels(admin)


def _press(member):
    i = MagicMock(spec=discord.Interaction, user=member)
    i.response = MagicMock(
        send_message=AsyncMock(), edit_message=AsyncMock(), send_modal=AsyncMock()
    )
    i.response.is_done = MagicMock(return_value=False)
    i.response.defer = AsyncMock(
        side_effect=lambda **_k: setattr(i.response.is_done, "return_value", True)
    )
    i.followup = MagicMock(send=AsyncMock(), edit_message=AsyncMock())
    i.message = MagicMock()
    return i


@pytest.mark.asyncio
async def test_stopping_reads_permission_at_the_press():
    stop = AsyncMock(return_value=("recap", None))
    view = _panel(_member(manage_messages=True), stop)
    select = next(c for c in view.children if isinstance(c, discord.ui.Select))
    select._values = ["2"]
    await select.callback(_press(_member()))  # no longer staff
    stop.assert_not_awaited()
    i = _press(_member(manage_messages=True))
    await select.callback(i)
    assert stop.await_args.args[1] == 2
    assert i.followup.send.await_args.kwargs["content"] == "recap"


@pytest.mark.asyncio
async def test_trying_a_style_is_private_and_locks_nothing():
    view = _panel(_member())
    i = _press(_member())
    await view.try_style.callback(i)
    sent = i.response.send_message.await_args.kwargs
    assert sent["ephemeral"] is True
    assert [f.name.split(" ", 1)[1] for f in sent["embed"].fields] == [
        "UwU",
        "Pirate",
        "Gangster",
        "Pig Latin",
    ]
    modal = TryModal("light")
    modal.text._value = "Hello my friend"
    i = _press(_member())
    await modal.on_submit(i)
    shown = i.response.edit_message.await_args.kwargs["embed"]
    assert "Ahoy me matey" in shown.fields[1].value
    assert uwulock_service._active == {}


def test_try_shows_a_different_result_for_each_style_and_fits():
    embed = build_try_embed(SAMPLE, "standard")
    assert len({f.value for f in embed.fields}) == 4
    assert len(build_try_embed("very lovely " * 25, "strong")) < 6000


def test_a_server_with_locks_off_says_so():
    embed = build_speech_embed(enabled=False, server=None, locks=[])
    assert "off in this server" in embed.fields[0].value


def test_a_full_house_and_a_server_lock_still_fit():
    """25 member locks fill Discord's list; the server lock has its own button."""
    guild = SimpleNamespace(get_member=lambda _id: None)
    running = [_lock(SERVER_USER_ID), *(_lock(n) for n in range(100, 125))]
    admin = SimpleNamespace(id=5, guild_permissions=discord.Permissions.all())
    view = SpeechPanelView(admin, guild, running, AsyncMock(), AsyncMock())
    assert len(_stoppable(view)) == 25
    assert "End the server lock" in _labels(view)
    embed = build_speech_embed(enabled=True, server=running[0], locks=running[1:])
    shown = embed.fields[0].value
    assert len(shown) <= 1024
    assert shown.endswith("more")
    assert all(line.endswith("so far") for line in shown.split("\n")[2:-1])
