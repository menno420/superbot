"""What a filter does: remove and warn, only remove, or only tell staff."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import discord
import pytest

from services import automod_service, filter_actions, message_filters, moderation_service
from services.automod_config import AutomodPolicy


@pytest.fixture(autouse=True)
def _fresh():
    filter_actions.reset_for_tests()
    yield
    filter_actions.reset_for_tests()


@pytest.fixture
def did(monkeypatch):
    calls = SimpleNamespace(
        auto_delete=AsyncMock(return_value=True), warn=AsyncMock(), flag=AsyncMock()
    )
    for name, mock in vars(calls).items():
        monkeypatch.setattr(moderation_service, name, mock)
    return calls


def _message():
    message = MagicMock()
    message.author = MagicMock(spec=discord.Member, id=7, mention="<@7>")
    message.channel.id = 3
    message.channel.send = AsyncMock()
    return message


@pytest.mark.parametrize(
    ("action", "gone", "removed", "warned", "told"),
    [("warn", True, 1, 1, 0), ("remove", True, 1, 0, 0), ("staff", False, 0, 0, 1)],
)
async def test_the_server_decides_what_happens(did, action, gone, removed, warned, told):
    message = _message()
    # A burst: every message goes, but one line and one note is enough.
    for message.id in (1, 2):
        assert (
            await filter_actions.act(
                message, rule="automod.caps", reason="loud", action=action
            )
            is gone
        )
    assert did.auto_delete.await_count == removed * 2
    assert did.warn.await_count == warned * 2
    assert did.flag.await_count == told
    assert message.channel.send.await_count == removed


@pytest.mark.parametrize("action", ["warn", "remove"])
async def test_nobody_is_warned_when_the_message_is_still_there(did, action):
    did.auto_delete.return_value = False
    message = _message()
    assert not await filter_actions.act(
        message, rule="automod.caps", reason="loud", action=action
    )
    message.channel.send.assert_not_awaited()
    did.warn.assert_not_awaited()


def _act(message):
    return filter_actions.act(
        message, rule="cleanup.prohibited_words", reason="word", action="warn"
    )


async def test_an_edit_during_the_removal_is_not_punished_again(did):
    """BUG-0044: two warnings for one message, and warnings add up to a timeout."""

    async def slow(*_args, **_kwargs):
        await asyncio.sleep(0)
        return True

    did.auto_delete.side_effect = slow
    message = _message()
    assert await asyncio.gather(_act(message), _act(message)) == [True, True]
    assert await _act(message)  # an event that comes in late
    assert did.auto_delete.await_count == did.warn.await_count == 1


async def test_a_failed_removal_leaves_the_next_event_free(did):
    did.auto_delete.side_effect = [False, True]
    message = _message()
    assert await asyncio.gather(_act(message), _act(message)) == [False, True]
    assert did.auto_delete.await_count == 2
    assert did.warn.await_count == 1


async def test_after_a_failure_only_one_of_the_waiting_events_acts(did):
    results = iter([False, True, True, True])

    async def slow(*_args, **_kwargs):
        result = next(results)
        await asyncio.sleep(0)
        return result

    did.auto_delete.side_effect = slow
    message = _message()
    done = await asyncio.gather(*(_act(message) for _ in range(4)))
    assert done == [False, True, True, True]
    assert did.auto_delete.await_count == 2
    assert did.warn.await_count == 1


async def test_a_removal_under_way_is_never_forgotten(did, monkeypatch):
    monkeypatch.setattr(filter_actions, "_REMEMBERED", 2)
    go_on = asyncio.Event()

    async def remove(message, **_kwargs):
        if message.id == 0:
            await go_on.wait()
        return True

    did.auto_delete.side_effect = remove
    slow = _message()
    slow.id = 0
    first = asyncio.create_task(_act(slow))
    for number in range(1, 6):
        other = _message()
        other.id = number
        assert await _act(other)
    second = asyncio.create_task(_act(slow))
    await asyncio.sleep(0)
    go_on.set()
    assert await asyncio.gather(first, second) == [True, True]
    assert did.warn.await_count == 6
    assert len(filter_actions._removals) <= 4


async def test_an_error_or_a_stop_never_leaves_the_other_event_waiting(did):
    did.auto_delete.side_effect = [asyncio.CancelledError(), True]
    message = _message()
    done = await asyncio.gather(_act(message), _act(message), return_exceptions=True)
    assert isinstance(done[0], asyncio.CancelledError)
    assert done[1] is True


def test_the_sentences_say_what_the_filters_do():
    """Links to this server have a line of their own; short messages are not caps."""
    from services.automod_config import MIN_CAPS_MESSAGE_LENGTH

    invites, caps = message_filters.BY_KEY["invites"], message_filters.BY_KEY["caps"]
    own = message_filters.BY_KEY["own_invites"]
    assert "other servers" in invites.about and "this server itself" in own.about
    assert "other" not in filter_actions.WHY[invites.rule]
    assert AutomodPolicy().own_invites_enabled  # nothing changes until somebody chooses
    assert f"fewer than {MIN_CAPS_MESSAGE_LENGTH} letters" in caps.about


def test_a_filter_that_only_tells_staff_does_not_hide_one_that_removes():
    policy = AutomodPolicy(
        enabled=True,
        invites_enabled=True,
        caps_enabled=True,
        invites_action="staff",
        caps_action="remove",
    )
    message = SimpleNamespace(
        content="COME AND JOIN MY SERVER RIGHT NOW PLEASE discord.gg/abc",
        guild=SimpleNamespace(id=1),
        author=SimpleNamespace(id=2, roles=[]),
        channel=SimpleNamespace(id=3),
    )
    found = [
        automod_service.evaluate(message, part)
        for part in message_filters.removing_first(policy)
    ]
    assert [v.rule for v in found] == ["automod.caps", "automod.invite_link"]
    assert [message_filters.action_of(policy, v.rule) for v in found] == [
        "remove",
        "staff",
    ]


def test_every_rule_has_words_and_an_action():
    import inspect
    import re

    rules = set(re.findall(r'rule="([^"]+)"', inspect.getsource(automod_service)))
    assert rules and rules <= filter_actions.WHY.keys()
    assert rules == {f.rule for f in message_filters.FILTERS if f.feature == "automod"}
    for f in message_filters.FILTERS:
        if f.feature == "automod":
            assert hasattr(AutomodPolicy(), f.action)


@pytest.mark.parametrize(
    ("known", "words", "pictures", "saved"),
    [
        ("default", [], "default", True),
        ("default", "a list of its own", "default", False),
        ("legacy_kv", [], "default", False),
        ("default", ["x"], "default", False),
        ("default", [], "legacy_kv", False),
    ],
)
async def test_only_a_server_that_starts_now_leaves_staff_alone(
    monkeypatch, known, words, pictures, saved
):
    async def resolve(_guild, feature, _name):
        return SimpleNamespace(provenance=known if feature == "automod" else pictures)

    set_value = AsyncMock()
    monkeypatch.setattr("services.settings_resolution.resolve_setting", resolve)
    lists = (words,) if isinstance(words, str) else ()
    words = [] if lists else words
    monkeypatch.setattr("services.word_lists.lists_of", AsyncMock(return_value=lists))
    monkeypatch.setattr("utils.db.get_prohibited_words", AsyncMock(return_value=words))
    monkeypatch.setattr(
        "services.settings_mutation.SettingsMutationPipeline.set_value", set_value
    )
    await message_filters.start_without_staff(MagicMock(id=1), MagicMock(), "user")
    assert set_value.await_count == int(saved)
