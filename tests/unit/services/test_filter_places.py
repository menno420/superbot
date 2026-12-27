"""A filter's own action and numbers in one channel or category."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from services import (
    automod_config,
    automod_service,
    change_words,
    command_routing,
    filter_actions,
    filter_places,
    message_filters,
)
from services.automod_config import AutomodPolicy

CHANNEL, CATEGORY = SimpleNamespace(id=1, category_id=2), SimpleNamespace(id=9, category_id=2)


def test_the_nearest_value_wins():
    values = {("channel", 1): {"spam_count": 10}, ("category", 2): {"spam_count": 20, "caps_percent": 90}}

    def here(name, channel, category):
        return filter_places.nearest(values, name, channel_id=channel, category_id=category)

    assert here("spam_count", 1, 2) == (10, "channel")
    assert here("spam_count", 9, 2) == (20, "category")
    assert here("caps_percent", 1, 2) == (90, "category")
    assert here("caps_percent", 1, None) is None


def test_a_place_gets_its_own_action_and_numbers():
    values = {("category", 2): {"spam_action": "remove", "spam_window_seconds": 30, "spam_count": 9}}
    server = AutomodPolicy(enabled=True, spam_enabled=True)
    there = message_filters.with_own_values(server, values, CHANNEL)
    assert (there.spam_action, there.spam_count, there.spam_window_here) == ("remove", 9, 30)
    # The other filters that count share the seconds of the server.
    assert there.spam_window_seconds == server.spam_window_seconds
    elsewhere = SimpleNamespace(id=5, category_id=None)
    assert message_filters.with_own_values(server, values, elsewhere) is server


def test_the_own_seconds_count_for_spam_only():
    policy = AutomodPolicy(
        enabled=True, spam_enabled=True, duplicate_enabled=True,
        spam_count=3, duplicate_count=3, spam_window_seconds=5, spam_window_here=60,
    )
    spam, same = automod_service.SpamTracker(), automod_service.DuplicateTracker()

    def send(text, at, using=policy):
        message = SimpleNamespace(
            content=text, guild=SimpleNamespace(id=1), author=SimpleNamespace(id=2, roles=[]),
            channel=SimpleNamespace(id=3),
        )
        found = automod_service.evaluate(message, using, now=at, tracker=spam, duplicate_tracker=same)
        return found and found.rule

    assert [send("hello", at) for at in (0, 20, 40)] == [None, None, "automod.spam"]
    import dataclasses

    spam.reset(), same.reset()
    without = dataclasses.replace(policy, spam_enabled=False)
    assert [send("hello", at, without) for at in (0, 20, 40)] == [None, None, None]


def test_filters_that_look_across_channels_keep_the_number_of_the_server():
    own = {f.key: f.place_settings for f in message_filters.FILTERS}
    assert own["cross_channel"] == ("cross_channel_spam_action",)
    assert own["duplicate"] == ("duplicate_action",)
    assert own["spam"] == ("spam_action", "spam_count", "spam_window_seconds")
    assert own["words"] == ("words_action",)
    assert own["own_invites"] == own["pictures"] == ()


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("spam_count", "1"), ("spam_count", 51), ("spam_count", "x"), ("spam_count", True),
        ("caps_action", "ban"), ("enabled", True), ("exempt_roles", "1"),
    ],
)
def test_a_value_that_can_not_be_is_refused(name, value):
    with pytest.raises(ValueError):
        filter_places.checked(name, value)


@pytest.fixture
def table(monkeypatch):
    rows = [{"scope_type": "channel", "scope_id": 1, "name": "spam_count", "value": "10"}]
    monkeypatch.setattr(filter_places.db, "list_for_guild", AsyncMock(return_value=rows))
    written = AsyncMock()
    monkeypatch.setattr(filter_places.db, "write", written)
    audit = AsyncMock()
    monkeypatch.setattr(filter_places, "emit_audit_action", audit)
    return SimpleNamespace(write=written, audit=audit)


async def _set(**values):
    return await message_filters.set_values(
        SimpleNamespace(id=4), SimpleNamespace(id=8), scope_type="channel", scope_id=1, values=values
    )


async def test_only_what_differs_is_written_and_the_way_back_is_known(table):
    assert await _set(spam_count=10, spam_action="staff") == {"spam_count": 10, "spam_action": None}
    assert table.write.await_args.kwargs["values"] == {"spam_action": "staff"}
    said = table.audit.await_args.kwargs
    card = change_words.change_card(
        subsystem=said["subsystem"], mutation_type=said["mutation_type"], target=said["target"],
        prev_value=said["prev_value"], new_value=said["new_value"],
    )
    assert card.title == "Automatic filters changed"
    assert card.lines == (("Where", "<#1>"), ("Spam: what happens", "Same as server → Only tell staff"))


async def test_nothing_is_written_when_nothing_differs_or_one_value_is_wrong(table):
    await _set(spam_count="10")
    for wrong in ({"spam_action": "staff", "spam_count": 900}, {"skip_staff": True}):
        with pytest.raises(ValueError):
            await _set(**wrong)
    table.write.assert_not_awaited()
    table.audit.assert_not_awaited()


async def test_a_value_under_older_limits_does_not_stop_the_filter(table):
    filter_places.db.list_for_guild.return_value.append(
        {"scope_type": "channel", "scope_id": 1, "name": "caps_percent", "value": "900"}
    )
    assert await filter_places._load(4)() == {("channel", 1): {"spam_count": 10}}


async def test_unreadable_values_mean_the_server_s(monkeypatch):
    monkeypatch.setattr(filter_places, "values_of", AsyncMock(side_effect=OSError))
    monkeypatch.setattr(command_routing, "get_filter_rules", AsyncMock(return_value={}))
    policy = AutomodPolicy(enabled=True, spam_enabled=True)
    assert (await message_filters.automod_in(4, CHANNEL, policy)).spam_enabled
    assert await message_filters.words_action_in(4, CATEGORY, "warn") == "warn"


@pytest.fixture
def settings(monkeypatch):
    from services import settings_resolution

    stored = {}
    monkeypatch.setattr(
        settings_resolution,
        "resolve_value",
        AsyncMock(side_effect=lambda _g, feature, name, default: stored.get((feature, name), default)),
    )
    filter_actions.reset_for_tests()
    return stored


def _message():
    message = MagicMock()
    message.author.mention = "<@7>"
    message.channel.send = AsyncMock()
    return message


@pytest.mark.parametrize(
    ("rule", "setting"),
    [
        ("automod.invite_link", ("automod", "invites_text")),
        ("cleanup.prohibited_words", ("cleanup", "words_text")),
        ("image_moderation.sexual", ("image_moderation", "member_text")),
    ],
)
async def test_a_server_can_have_its_own_words(settings, rule, setting):
    ours = filter_actions.our_text(rule)
    assert await filter_actions._text_for(1, rule) == ours
    settings[setting] = "  please ask\nstaff first  "
    message = _message()
    await filter_actions._tell_member(message, rule)
    assert message.channel.send.await_args.args[0] == "<@7>, please ask staff first"
    # Somebody can write @everyone in it; only the member is notified.
    assert message.channel.send.await_args.kwargs["allowed_mentions"].everyone is False


async def test_a_server_can_switch_the_line_off(settings):
    settings[("automod", "tell_member")] = False
    settings[("automod", "caps_text")] = "shh"
    message = _message()
    await filter_actions._tell_member(message, "automod.caps")
    message.channel.send.assert_not_awaited()


def test_a_text_that_is_too_long_is_refused():
    automod_config.check_member_text("x" * automod_config.MAX_TEXT_LENGTH)
    with pytest.raises(ValueError):
        automod_config.check_member_text("x" * (automod_config.MAX_TEXT_LENGTH + 1))

