"""Who changed what, and putting one change back through the owner of that choice."""

from __future__ import annotations

from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from services import change_history as history
from services.audit_events import emit_audit_action

NOW = datetime(2026, 12, 28, 10, 0, tzinfo=timezone.utc)
MEMBER = SimpleNamespace(id=8)


@pytest.fixture
def guild():
    channels = {
        55: SimpleNamespace(id=55, name="memes", type="text", category_id=9),
        9: SimpleNamespace(id=9, name="Games", type="category"),
    }
    guild = MagicMock(id=4)
    guild.me = SimpleNamespace(id=900)
    guild.get_channel = channels.get
    guild.get_role = {7: SimpleNamespace(name="Staff")}.get
    guild.get_member = {8: SimpleNamespace(display_name="Menno")}.get
    return guild


def _row(kind, target, before, after, subsystem="cog_routing", **over):
    return {
        "id": 3, "at": NOW, "actor_id": 8, "source": "website", "topic": "filters",
        "subsystem": subsystem, "kind": kind, "target": target,
        "before": before, "after": after, "undo_of": None, "undone": False, **over,
    }


@pytest.fixture
def table(monkeypatch):
    stub = SimpleNamespace(
        add=AsyncMock(), get=AsyncMock(), last_for=AsyncMock(return_value=None),
        page=AsyncMock(return_value=[]), people=AsyncMock(return_value=[]),
    )
    monkeypatch.setattr(history, "db", stub)
    return stub


async def _emit(**over):
    given = {
        "mutation_id": "x", "subsystem": "automod", "mutation_type": "set_value",
        "target": "setting:automod.caps_action", "scope": "guild", "guild_id": 4,
        "prev_value": "warn", "new_value": "staff", "actor_id": 8, "actor_type": "user",
        "occurred_at": NOW,
    }
    return await emit_audit_action(**{**given, **over})


async def test_a_saved_change_is_remembered_with_where_it_was_made(table):
    await _emit()
    token = history.source.set("website")
    await _emit(record=("a", "b"))
    history.source.reset(token)
    first, second = (c.kwargs for c in table.add.await_args_list)
    assert (first["before"], first["after"], first["source"]) == ("warn", "staff", "discord")
    assert (second["before"], second["after"], second["source"]) == ("a", "b", "website")
    assert first["topic"] == "filters" and first["undo_of"] is None


@pytest.mark.parametrize(
    "over",
    [
        {"mutation_type": "warn"}, {"guild_id": None}, {"new_value": "warn"},
        {"actor_type": "backfill"},
    ],
)
async def test_what_is_not_a_choice_of_the_server_is_not_kept(table, over):
    await _emit(**over)
    table.add.assert_not_awaited()


async def test_a_history_that_fails_does_not_undo_the_change(table):
    table.add.side_effect = OSError
    assert await _emit() is True


@pytest.mark.parametrize(
    ("kind", "target", "subsystem", "topic"),
    [
        ("set_value", "setting:automod.enabled", "automod", "filters"),
        ("set_value", "setting:cleanup.words_action", "cleanup", "filters"),
        ("set_value", "setting:cleanup.spam_window_seconds", "cleanup", "settings"),
        ("set_value", "setting:ai.ai_enabled", "ai", "ai"),
        ("set_ai_place", "channel:55", "ai", "ai"),
        ("set_place_features", "channel:55", "cog_routing", "features"),
        ("set_place_filter_values", "channel:55", "cog_routing", "filters"),
        ("upsert_binding", "binding:xp.announce_channel", "xp", "settings"),
    ],
)
def test_every_change_has_its_heading(kind, target, subsystem, topic):
    assert history.topic_of(subsystem, kind, target) == topic


@pytest.mark.parametrize(
    ("row", "title", "changes"),
    [
        (
            _row("set_place_filters", "channel:55", {"filter:own_invites": None}, {"filter:own_invites": False}),
            "Automatic filters in #memes",
            [("Links to this server", "Same as category", "Allow")],
        ),
        (
            _row("set_place_features", "category:9", {"mining": True}, {"mining": None}),
            "Features in 📁 Games",
            [("Mining", "On", "Same as server")],
        ),
        (
            _row("set_place_filter_values", "channel:55", {"spam_count": None, "spam_action": "warn"}, {"spam_count": 9, "spam_action": "staff"}),
            "Automatic filters in #memes",
            [("Spam: how many messages", "Same as category", "9"), ("Spam: what happens", "Remove and warn", "Only tell staff")],
        ),
        (
            _row("set_value", "setting:automod.exempt_roles", "", "7,70", "automod"),
            "Automatic filters: Roles the filters skip",
            [("", "Nothing", "@Staff a deleted role")],
        ),
        (
            _row("set_cog_routing", "guild:guild:fishing", None, False),
            "Fishing for the whole server",
            [("", "On", "Off")],
        ),
        (
            _row("set_ai_place", "channel:55", None, "disabled", "ai"),
            "AI answers in #memes",
            [("", "Same as category", "Stays quiet")],
        ),
        (
            _row("prohibited_word_remove", "word:spam*", "spam*", None, "cleanup"),
            "Blocked word taken off the list: spam*",
            [],
        ),
        (
            _row("upsert_binding", "binding:logging.mod_channel", None, "77", "logging"),
            "Server log: Log channel for staff",
            [("", "Nothing", "a deleted channel")],
        ),
    ],
)
def test_a_change_reads_like_the_pages(guild, row, title, changes):
    said = history.say(row, guild)
    assert (said.title, list(said.changes)) == (title, changes)


def test_who_did_it(guild):
    names = [history.person(guild, who) for who in (8, None, 900, 12)]
    assert names == ["Menno", "SuperBot", "SuperBot", "somebody who left"]


# ── putting one back ────────────────────────────────────────────────────────


@pytest.fixture
def now(monkeypatch):
    is_now = AsyncMock()
    monkeypatch.setattr(history, "_now", is_now)
    return is_now


@pytest.fixture
def place(monkeypatch):
    from services import command_routing

    write = AsyncMock()
    monkeypatch.setattr(command_routing, "set_place", write)
    return write


FILTER = _row("set_place_filters", "channel:55", {"filter:caps": None}, {"filter:caps": False})


async def test_undo_gives_the_old_value_to_the_same_owner(guild, table, now, place):
    table.get.return_value = FILTER
    now.return_value = {"filter:caps": False}

    async def save(**_kwargs):
        assert history.restore.get().entry["undo_of"] == 3  # so the new row says what it put back

    place.side_effect = save
    said, warning = await history.undo(guild, MEMBER, 3)
    assert place.await_args.kwargs == {
        "guild_id": 4, "scope_type": "channel", "scope_id": 55,
        "choices": {"filter:caps": None}, "actor_id": 8, "what": "filters",
    }
    assert said.changes == (("Caps", "Allow", "Same as category"),) and warning == ""
    assert history.restore.get() is None


async def test_a_change_since_is_said_first_and_only_that_one_is_agreed_to(guild, table, now, place):
    table.get.return_value = FILTER
    now.return_value = {"filter:caps": True}
    table.last_for.return_value = {"actor_id": 12}
    with pytest.raises(history.ChangedSinceError) as since:
        await history.undo(guild, MEMBER, 3)
    assert since.value.now == "Caps: Filter" and since.value.later == {"actor_id": 12}
    place.assert_not_awaited()
    # Somebody was faster again: what the person agreed to is not what is there now.
    now.return_value = {"filter:caps": False, "filter:spam": True}
    with pytest.raises(history.ChangedSinceError):
        await history.undo(guild, MEMBER, 3, seen=since.value.seen)
    now.return_value = {"filter:caps": True}
    await history.undo(guild, MEMBER, 3, seen=since.value.seen)
    place.assert_awaited_once()


async def test_an_emptied_text_is_not_changed_since(guild, table, now, monkeypatch):
    save = AsyncMock(return_value="")
    monkeypatch.setattr(history, "_setting_back", save)
    table.get.return_value = _row("set_value", "setting:automod.caps_text", "No shouting", "", "automod")
    now.return_value = None  # how an empty value reads back
    await history.undo(guild, MEMBER, 3)
    save.assert_awaited_once()
    table.get.return_value = _row("set_value", "setting:automod.caps_text", "", "No shouting", "automod")
    with pytest.raises(history.UndoError, match="like that already"):
        await history.undo(guild, MEMBER, 3)


async def test_who_changed_it_since_is_asked_for_the_same_choice(guild, table, now):
    table.get.return_value = _row(
        "set_place_filters", "channel:55",
        {"filter:caps": None, "filter:spam": None}, {"filter:caps": False, "filter:spam": False},
    )
    now.return_value = {"filter:caps": True, "filter:spam": False}
    with pytest.raises(history.ChangedSinceError):
        await history.undo(guild, MEMBER, 3)
    assert table.last_for.await_args.kwargs == {"conn": None, "kinds": ["set_place_filters"], "keys": ["filter:caps"]}
    table.get.return_value = _row("upsert_binding", "binding:logging.mod_channel", "55", "77", "logging")
    now.return_value = None
    with pytest.raises(history.ChangedSinceError):
        await history.undo(guild, MEMBER, 3)
    assert table.last_for.await_args.kwargs == {"conn": None, "kinds": ["clear_binding", "upsert_binding"], "keys": None}


@pytest.mark.parametrize(
    "row",
    [
        _row("set_place_features", "channel:55", {"moderation": False}, {"moderation": None}),
        _row("set_cog_routing", "channel:55:ModerationCog", False, True),
    ],
)
async def test_an_undo_does_not_switch_protection_off_for_a_channel(guild, table, now, place, row):
    table.get.return_value = row
    now.return_value = row["after"]
    with pytest.raises(history.UndoError, match="can not be switched off"):
        await history.undo(guild, MEMBER, 3)
    place.assert_not_awaited()


async def test_a_switch_saved_under_the_name_of_a_cog_is_found(guild, monkeypatch):
    from services import command_routing

    key = command_routing.feature_key("ModerationCog")
    assert key != "ModerationCog"
    monkeypatch.setattr(
        history.db, "place", AsyncMock(return_value=[{"cog_name": key, "enabled": False}])
    )
    row = _row("set_cog_routing", "guild:guild:ModerationCog", None, False)
    assert await history._snapshot(None, guild.id, row) is False


async def test_nothing_to_do_is_not_a_change(guild, table, now, place):
    table.get.return_value = FILTER
    now.return_value = {"filter:caps": None}
    with pytest.raises(history.UndoError, match="like that already"):
        await history.undo(guild, MEMBER, 3)
    table.get.return_value = None
    with pytest.raises(history.UndoError, match="no longer in the history"):
        await history.undo(guild, MEMBER, 3)
    place.assert_not_awaited()


async def test_a_deleted_channel_can_not_be_put_back(guild, table, now, place):
    table.get.return_value = {**FILTER, "target": "channel:77"}
    now.return_value = {"filter:caps": False}
    with pytest.raises(history.UndoError, match="no longer there"):
        await history.undo(guild, MEMBER, 3)
    place.assert_not_awaited()


@pytest.mark.parametrize(("before", "method"), [("warn", "set_value"), (None, "clear_value")])
async def test_a_setting_goes_back_and_nobody_chose_stays_that(
    guild, table, now, monkeypatch, before, method
):
    from services import settings_mutation

    save = AsyncMock(return_value=SimpleNamespace(projection_committed=True))
    monkeypatch.setattr(settings_mutation.SettingsMutationPipeline, method, save)
    monkeypatch.setattr(settings_mutation, "save_warning", lambda _r: "")
    table.get.return_value = _row("set_value", "setting:automod.caps_action", before, "staff", "automod")
    now.return_value = "staff"
    await history.undo(guild, MEMBER, 3)
    assert save.await_args.args[1:3] == ("automod", "caps_action")
    assert MEMBER in save.await_args.args  # the owner of the choice asks for the rights


async def test_a_feature_without_a_choice_goes_back_on(guild, table, now, monkeypatch):
    from services import command_routing

    save = AsyncMock()
    monkeypatch.setattr(command_routing, "set_policy", save)
    table.get.return_value = _row("set_cog_routing", "guild:guild:fishing", None, False)
    now.return_value = False
    await history.undo(guild, MEMBER, 3)
    assert save.await_args.kwargs["enabled"] is True
    now.return_value = True  # "on" and "nobody chose" are the same thing for a server
    with pytest.raises(history.UndoError):
        await history.undo(guild, MEMBER, 3)


async def test_words_go_back_both_ways(guild, table, now, monkeypatch):
    from services import prohibited_words_service as words

    add, remove = AsyncMock(), AsyncMock()
    monkeypatch.setattr(words, "add_prohibited_word", add)
    monkeypatch.setattr(words, "remove_prohibited_word", remove)
    table.get.return_value = _row("prohibited_word_add", "word:x1", None, "x1", "cleanup")
    now.return_value = "x1"
    await history.undo(guild, MEMBER, 3)
    remove.assert_awaited_once_with(4, "x1", actor_id=8)
    table.get.return_value = _row("prohibited_word_remove", "word:x1", "x1", None, "cleanup")
    now.return_value = None
    await history.undo(guild, MEMBER, 3)
    add.assert_awaited_once_with(4, "x1", actor_id=8)


async def test_a_channel_only_the_bots_owner_chooses_is_not_offered(guild, table, now):
    row = _row("upsert_binding", "binding:ai.audit_channel", None, "55", "ai")
    assert not history.can_undo(row)
    table.get.return_value = row
    with pytest.raises(history.UndoError, match="in Discord"):
        await history.undo(guild, MEMBER, 3)


async def test_one_odd_row_does_not_take_the_page_away(guild, table):
    odd = _row("set_place_filters", "channel:55", 5, {"filter:caps": False})
    table.page.return_value = [odd, FILTER]
    found = await history.entries(guild)
    assert [e["title"] for e in found["entries"]] == ["Automatic filters in #memes"]


async def test_a_page_says_when_there_is_more(guild, table):
    table.page.return_value = [
        {**FILTER, "id": 100 - n, "undone": n == 0, "undone_by": 8, "undone_at": NOW}
        for n in range(history.PAGE + 1)
    ]
    table.people.return_value = [8]
    found = await history.entries(guild, topic="nonsense")
    assert len(found["entries"]) == history.PAGE
    assert found["more"] == found["entries"][-1]["id"]
    assert found["entries"][0]["undone"] == {"who": "Menno", "at": NOW.isoformat()}
    assert found["people"] == [{"id": "8", "name": "Menno"}]
    assert table.page.await_args.kwargs["topic"] is None


async def test_old_confirmation_refused_even_when_value_returns_to_original(guild, table, now, place):
    table.get.return_value = FILTER
    now.return_value = {"filter:caps": True}
    with pytest.raises(history.ChangedSinceError) as review:
        await history.undo(guild, MEMBER, 3)
    now.return_value = FILTER["after"]
    with pytest.raises(history.ChangedSinceError):
        await history.undo(guild, MEMBER, 3, seen=review.value.seen)
    place.assert_not_awaited()


async def test_no_direct_restore_of_unprotected_ai_place(guild, table):
    row = _row("set_ai_place", "channel:55", "enabled", "disabled", "ai")
    table.get.return_value = row
    assert not history.can_undo(row)
    with pytest.raises(history.UndoError, match="Channels"):
        await history.undo(guild, MEMBER, 3)


async def test_confirmation_does_not_transfer_to_another_change(guild, table, now, place):
    table.get.return_value = FILTER
    now.return_value = {"filter:caps": True}
    with pytest.raises(history.ChangedSinceError) as first:
        await history.undo(guild, MEMBER, 3)
    table.get.return_value = {**FILTER, "id": 4}
    with pytest.raises(history.ChangedSinceError):
        await history.undo(guild, MEMBER, 4, seen=first.value.seen)
    place.assert_not_awaited()


async def test_confirmation_tracks_reviewer_and_newer_equal_value(guild, table, now, place):
    table.get.return_value = FILTER
    now.return_value = {"filter:caps": True}
    table.last_for.return_value = {"id": 10, "actor_id": 12}
    with pytest.raises(history.ChangedSinceError) as first:
        await history.undo(guild, MEMBER, 3)
    with pytest.raises(history.ChangedSinceError):
        await history.undo(guild, SimpleNamespace(id=9), 3, seen=first.value.seen)
    table.last_for.return_value = {"id": 12, "actor_id": 12}
    with pytest.raises(history.ChangedSinceError):
        await history.undo(guild, MEMBER, 3, seen=first.value.seen)
    place.assert_not_awaited()
