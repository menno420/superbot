"""A server's own lists of blocked words: what is saved, what they catch, and what happens."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from cogs.cleanup import word_filter
from core.runtime import guild_config
from services import (
    change_history,
    change_words,
    command_routing,
    filter_actions,
    filter_places,
    message_filters,
    word_lists,
)
from services.word_lists import WordList, WordListError

GUILD = 77


def _list(number=1, name="Spoilers", words=("ending",), enabled=True, action="remove", text=""):
    return WordList(number, name, tuple(words), enabled, action, text)


@pytest.fixture
def table(monkeypatch):
    """The table in memory, with what was reported."""
    rows, reports = {}, []

    async def rows_of(_guild):
        return [dict(row) for row in rows.values()]

    async def add(_guild, values, *, list_id=None):
        number = list_id or len(rows) + 1
        rows[number] = {"id": number, **values}
        return number

    async def change(_guild, number, edit):
        if number not in rows:
            return None
        now = rows[number]
        after = {k: v for k, v in edit(dict(now)).items() if v != now[k]}
        before = {k: now[k] for k in after}
        now.update(after)
        return before, after

    async def delete(_guild, number):
        return rows.pop(number, None)

    async def report(**said):
        reports.append(said)

    monkeypatch.setattr(word_lists.db, "list_for_guild", rows_of)
    monkeypatch.setattr(word_lists.db, "add", add)
    monkeypatch.setattr(word_lists.db, "change", change)
    monkeypatch.setattr(word_lists.db, "delete", delete)
    monkeypatch.setattr(word_lists, "emit_audit_action", report)
    guild_config._reset_for_tests()
    yield SimpleNamespace(rows=rows, reports=reports)
    guild_config._reset_for_tests()
    word_lists.forget_guild(GUILD)


async def test_a_new_list_starts_off_and_only_removes(table):
    await word_lists.create(GUILD, {"name": " My  list ", "words": word_lists.split("B a, c*\nb A\n\n")}, actor_id=8)
    (one,) = await word_lists.lists_of(GUILD)
    assert (one.name, one.words, one.enabled, one.action) == ("My list", ("b a", "c*"), False, "remove")


async def test_a_whole_list_is_one_line_in_the_log_and_history(table):
    number = await word_lists.create(GUILD, {"name": "Swearing"}, actor_id=8)
    await word_lists.change(GUILD, number, {}, add=[f"word{n}" for n in range(50)], actor_id=8)
    assert len(table.reports) == 2
    before, after = table.reports[1]["record"]
    assert before == {"words": []} and len(after["words"]) == 50
    assert not await word_lists.change(GUILD, number, {}, add=["word1"], actor_id=8)
    assert len(table.reports) == 2


@pytest.mark.parametrize(
    ("values", "why"),
    [
        ({"name": ""}, "name"),
        ({"name": "blocked WORDS"}, "already"),
        ({"name": "x" * 41}, "40"),
        ({"name": "x", "words": ["*"]}, "every message"),
        ({"name": "x", "words": ["a" * 101]}, "100"),
        ({"name": "x", "words": [f"w{n}" for n in range(501)]}, "500"),
        ({"name": "x", "words": [5]}, "text"),
        ({"name": "x", "action": "ban"}, "actions"),
        ({"name": "x", "enabled": "yes"}, "on or off"),
        ({"name": "x", "guild_id": 5}, "does not have"),
        ({"name": "x", "words": ["e"], "enabled": True}, "choose the channels"),
        ({"name": "x", "words": ["e*"], "enabled": True}, "choose the channels"),
        ({"name": "x", "words": ["e\uff0a"], "enabled": True}, "choose the channels"),
        ({"name": "x", "words": ["e\u200b*"], "enabled": True}, "choose the channels"),
        ({"name": "x", "words": ["\uff0a"]}, "every message"),
    ],
)
async def test_what_can_not_be_is_refused_in_words(table, values, why):
    with pytest.raises(WordListError, match=why):
        await word_lists.create(GUILD, values, actor_id=8)
    assert not table.rows and not table.reports


async def test_a_letter_never_counts_for_the_whole_server(table):
    number = await word_lists.create(GUILD, {"name": "No e", "words": ["e"]}, actor_id=8)
    with pytest.raises(WordListError, match="single letter"):
        await word_lists.change(GUILD, number, {"enabled": True}, actor_id=8)
    other = await word_lists.create(GUILD, {"name": "On", "words": ["ok"], "enabled": True}, actor_id=8)
    with pytest.raises(WordListError, match="single letter"):
        await word_lists.change(GUILD, other, {}, add=["e"], actor_id=8)


async def test_there_is_a_most(table):
    for n in range(word_lists.MAX_LISTS):
        await word_lists.create(GUILD, {"name": f"List {n}"}, actor_id=8)
    with pytest.raises(WordListError, match="at most 10 lists"):
        await word_lists.create(GUILD, {"name": "One more"}, actor_id=8)


@pytest.mark.parametrize(
    ("words", "text", "strict", "caught"),
    [
        (["ending"], "the ENDING was sad", False, True),
        (["ending"], "the bending", False, False),
        (["plot twist"], "what a plot twist!", False, True),
        (["ending"], "the e n d i n g was", False, False),
        (["ending"], "the e n d i n g was", True, True),
        (["e"], "Hello", False, True),
        (["e"], "sad", False, False),
        # A link, a mention or an emoji is not a letter that somebody wrote.
        (["e"], "hi https://example.com/e <:smile:123> <@55>", False, False),
        (["e", "sad"], "so sad", False, True),
        ([], "anything", True, False),
    ],
)
def test_what_a_list_catches(words, text, strict, caught):
    assert _list(words=words).catches(text, strict=strict) is caught


@pytest.fixture
def server(monkeypatch):
    """Lists and choices of a server, and what was done with a message."""
    has = SimpleNamespace(lists=(), rules={}, values={}, staff=False, done=[], removes=True)

    async def act(_message, **what):
        has.done.append((what["which"] if "which" in what else "words", what["action"]))
        return what["action"] != "staff" and has.removes

    async def setting(_guild, _feature, name, default):
        return default

    monkeypatch.setattr(word_filter, "text_to_check", AsyncMock(side_effect=lambda _b, m: m.content))
    monkeypatch.setattr(word_lists, "lists_of", AsyncMock(side_effect=lambda _g: has.lists))
    monkeypatch.setattr(command_routing, "get_filter_rules", AsyncMock(side_effect=lambda _g: has.rules))
    monkeypatch.setattr(filter_places, "values_of", AsyncMock(side_effect=lambda _g: has.values))
    monkeypatch.setattr(message_filters, "skips_staff", AsyncMock(side_effect=lambda *_a: has.staff))
    monkeypatch.setattr("services.settings_resolution.resolve_value", setting)
    monkeypatch.setattr(filter_actions, "act", act)
    return has


def _message(text="the ending"):
    return SimpleNamespace(
        content=text, guild=SimpleNamespace(id=GUILD), author=SimpleNamespace(id=5),
        channel=SimpleNamespace(id=1, category_id=2),
    )


async def _check(message=None, words=()):
    return await word_filter.check(None, message or _message(), words, False)


async def test_a_list_works_where_it_was_chosen(server):
    server.lists = (_list(enabled=False),)
    assert not await _check() and not server.done
    server.rules = {("channel", 1): {"filter:list:1": True}}
    assert await _check() and server.done == [("list:1", "remove")]
    server.rules = {("category", 2): {"filter:list:1": True}, ("channel", 1): {"filter:list:1": False}}
    assert not await _check()


async def test_a_channel_has_its_own_action_for_a_list(server):
    server.lists = (_list(),)
    server.values = {("channel", 1): {"list:1_action": "warn"}}
    assert await _check() and server.done == [("list:1", "warn")]


async def test_the_strictest_list_acts_first(server):
    server.lists = (_list(1, action="staff"), _list(2, action="remove"), _list(3, action="warn"))
    assert await _check(words=["ending"])
    assert server.done == [("list:3", "warn")]
    # The bot may not remove here: staff still hear about it.
    server.done.clear()
    server.removes = False
    assert not await _check()
    assert server.done[-1] == ("list:1", "staff")


async def test_staff_are_left_alone_by_lists_too(server):
    server.lists, server.staff = (_list(),), True
    assert not await _check() and not server.done


async def test_lists_that_can_not_be_read_do_not_stop_the_blocked_words(server, monkeypatch):
    monkeypatch.setattr(word_lists, "lists_of", AsyncMock(side_effect=OSError))
    assert await _check(words=["ending"]) and server.done == [("words", "remove")]


async def test_old_messages_are_swept_by_the_lists_that_remove_here(server):
    server.lists = (
        _list(1, words=("ending", "e")), _list(2, words=("off",), enabled=False),
        _list(3, words=("told",), action="staff"),
    )
    assert await message_filters.words_to_sweep(GUILD, _message().channel) == ["ending"]


async def test_only_a_list_of_this_server_can_be_chosen(server):
    guild, member = SimpleNamespace(id=GUILD), SimpleNamespace(id=8)
    place = {"scope_type": "channel", "scope_id": 1}
    with pytest.raises(ValueError, match="list:9"):
        await message_filters.choose(guild, member, **place, choices={"list:9": True})
    with pytest.raises(filter_places.FilterValueError):
        await message_filters.set_values(guild, member, **place, values={"list:9_action": "warn"})


async def test_the_member_reads_the_line_of_the_list(monkeypatch):
    async def setting(_guild, _feature, name, default):
        return True if name == "tell_member" else default

    monkeypatch.setattr("services.settings_resolution.resolve_value", setting)
    assert await filter_actions._text_for(GUILD, "cleanup.word_list", "no spoilers please") == "no spoilers please"
    assert "blocked here" in await filter_actions._text_for(GUILD, "cleanup.word_list")


def test_a_change_is_told_in_words(monkeypatch):
    monkeypatch.setitem(word_lists._names, (GUILD, "list:1"), "Spoilers")
    guild = SimpleNamespace(id=GUILD, me=None)
    row = {
        "kind": "set_word_list", "target": "word_list:1",
        "before": {"words": ["a1", "b1"], "enabled": False, "action": "remove"},
        "after": {"words": ["b1", "c1"], "enabled": True, "action": "warn"},
    }
    said = change_history.say(row, guild)
    assert said.title == "Word list changed: Spoilers"
    assert said.changes == (
        ("Words", "2 words", "2 words: added c1; taken off a1"),
        ("For the whole server", "Off", "On"),
        ("What happens", "Remove only", "Remove and warn"),
    )
    place = {
        "kind": "set_place_filters", "target": "channel:5",
        "before": {"filter:list:1": None, "filter:list:2": None}, "after": {"filter:list:1": True, "filter:list:2": True},
    }
    guild.get_channel = lambda _i: None
    names = [name for name, _, _ in change_history.say(place, guild).changes]
    assert names == ["Spoilers", "A deleted word list"]
    assert change_words.filter_setting(guild, "list:1_action") == "Spoilers: what happens"
    assert change_words.filter_value("list:1_action", "staff") == "Only tell staff"
    card = change_words.change_card(
        subsystem="cleanup", mutation_type="set_word_list", target="word_list:1",
        prev_value=None, new_value="Word list changed: Spoilers\nWords: 2 words → 3 words: added x",
    )
    assert card.title == "Word list changed: Spoilers"
    assert card.lines == (("Words", "2 words → 3 words: added x"),)
