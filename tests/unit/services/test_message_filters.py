"""Whose choice counts for a filter in one place, and what saving one writes."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from services import channel_types, command_routing, message_filters
from services.automod_config import AutomodPolicy
from services.image_moderation_config import ImageModerationPolicy

CHANNEL, CATEGORY = 10, 20


@pytest.mark.parametrize(
    ("server", "category", "skipped", "channel", "on", "source"),
    [
        (True, None, False, None, True, "server"),
        (False, None, False, None, False, "server"),
        (True, False, False, None, False, "category"),
        (False, True, False, None, True, "category"),
        (True, True, True, None, False, "skipped"),
        (True, False, False, True, True, "channel"),
        (False, None, True, True, True, "channel"),
        (True, True, False, False, False, "channel"),
    ],
)
def test_the_nearest_choice_wins(server, category, skipped, channel, on, source):
    rules = {}
    if category is not None:
        rules[("category", CATEGORY)] = {"filter:caps": category}
    if channel is not None:
        rules[("channel", CHANNEL)] = {"filter:caps": channel}
    # A choice about another filter says nothing about this one.
    rules.setdefault(("channel", CHANNEL), {})["filter:spam"] = not on
    decision = message_filters.decide(
        "caps",
        server_on=server,
        rules=rules,
        channel_id=CHANNEL,
        category_id=CATEGORY,
        skipped={CHANNEL} if skipped else set(),
    )
    assert (decision.on, decision.source) == (on, source)


def test_the_filters_are_the_ones_the_bot_has():
    policy = AutomodPolicy()
    for f in message_filters.FILTERS:
        if f.feature == "automod":
            assert hasattr(policy, f.setting)
    flags = {name for name in vars(policy) if name.endswith("_enabled")}
    listed = {f.setting for f in message_filters.FILTERS if f.feature == "automod"}
    assert listed == flags


def test_a_channel_type_never_touches_a_filter():
    for f in message_filters.FILTERS:
        name = command_routing.FILTER_PREFIX + f.key
        assert command_routing.is_protection(name)
        assert name not in command_routing.place_features()
        for kind in channel_types.TYPES:
            assert name not in kind.choices()


def _rows(*rows):
    return AsyncMock(
        return_value=[
            {"scope_type": s, "scope_id": i, "cog_name": n, "enabled": on}
            for s, i, n, on in rows
        ]
    )


@pytest.mark.asyncio
async def test_features_and_filters_do_not_see_each_others_choices(monkeypatch):
    monkeypatch.setattr(
        command_routing.db,
        "list_for_guild",
        _rows(("channel", 5, "mining", False), ("channel", 5, "filter:caps", False)),
    )
    command_routing._forget(77)
    features = await command_routing.get_rules(77)
    filters = await command_routing.get_filter_rules(77)
    command_routing._forget(77)
    assert features == {("channel", 5): {"mining": False}}
    assert filters == {("channel", 5): {"filter:caps": False}}
    assert [r["cog_name"] for r in await command_routing.list_for_guild(77)] == [
        "mining"
    ]


@pytest.fixture
def saved(monkeypatch):
    """What :func:`message_filters.choose` writes, and the lists it starts from."""
    state = SimpleNamespace(rules={}, automod=set(), pictures=set(), log=[])

    async def set_place(*, choices, what, **_):
        state.log.append((what, dict(choices)))

    async def set_value(_self, _guild, feature, name, value, _actor):
        state.log.append((feature, name, value))

    monkeypatch.setattr(command_routing, "set_place", set_place)
    monkeypatch.setattr(
        command_routing, "get_filter_rules", AsyncMock(side_effect=lambda _: state.rules)
    )
    monkeypatch.setattr(
        "services.settings_mutation.SettingsMutationPipeline.set_value", set_value
    )
    monkeypatch.setattr(
        "services.automod_config.load_policy",
        AsyncMock(
            side_effect=lambda _: AutomodPolicy(
                exempt_channel_ids=frozenset(state.automod)
            )
        ),
    )
    monkeypatch.setattr(
        "services.image_moderation_config.load_policy",
        AsyncMock(
            side_effect=lambda _: ImageModerationPolicy(
                exempt_channel_ids=frozenset(state.pictures)
            )
        ),
    )
    return state


def _choose(choices, scope="channel", place=5):
    return message_filters.choose(
        MagicMock(id=1), MagicMock(id=2), scope_type=scope, scope_id=place, choices=choices
    )


@pytest.mark.asyncio
async def test_one_choice_writes_one_choice(saved):
    before, warning = await _choose({"caps": False})
    assert saved.log == [("filters", {"filter:caps": False})]
    assert (before, warning) == ({"caps": None}, "")


@pytest.mark.asyncio
async def test_a_skipped_channel_keeps_what_the_list_did(saved):
    """One filter goes back to the server; the others stay off, as the list had them."""
    saved.automod, saved.pictures = {5, 6}, {5}
    before, _ = await _choose({"invites": None})
    (what, choices), left_list = saved.log
    assert what == "filters"
    assert choices.pop("filter:invites") is None
    assert choices == {
        f"filter:{f.key}": False
        for f in message_filters.FILTERS
        if f.feature == "automod" and f.key != "invites" and not f.within
    }
    # The choices come first: they win over the list, so nothing is open in between.
    assert left_list == ("automod", "exempt_channels", "6")
    # Undo means "off", not "as the server".
    assert before == {"invites": False}


@pytest.mark.asyncio
async def test_words_leave_the_list_of_skipped_channels_alone(saved):
    saved.automod = {5}
    await _choose({"words": False})
    assert saved.log == [("filters", {"filter:words": False})]


@pytest.mark.asyncio
async def test_an_unknown_filter_is_refused(saved):
    with pytest.raises(ValueError, match="no such filter"):
        await _choose({"xp": False})
    assert saved.log == []
