"""The filters panel in Discord: the same answer as the bot, and who may change it."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import discord
import pytest

from services import message_filters
from services.automod_config import AutomodPolicy
from views.moderation import filters_panel
from views.moderation.filters_panel import FiltersPanel

LIMITS = filters_panel.automod_config.LIMITS


def _state(**over):
    on = {"invites": True, "caps": True, "words": True}
    state = {
        "main": True,
        "filters": [
            {"key": f.key, "on": on.get(f.key, False), "action": "warn"}
            for f in message_filters.FILTERS
        ],
        "choices": [
            {"scope": "channel", "id": "5", "filters": {"invites": False}},
            {"scope": "category", "id": "9", "filters": {"spam": True}},
        ],
        "skipped": {"automod": ["6"], "image_moderation": []},
        "skip_staff": True,
        "words": [],
    }
    return {**state, **over}


def _channel(channel_id, name, category_id=None):
    channel = MagicMock(spec=discord.TextChannel, id=channel_id, category_id=category_id)
    channel.name, channel.mention = name, f"<#{channel_id}>"
    return channel


@pytest.fixture
def panel():
    category = MagicMock(
        spec=discord.CategoryChannel, id=9, mention="<#9>", category_id=None
    )
    category.name = "Games"
    channels = {
        5: _channel(5, "partners"),
        6: _channel(6, "rules"),
        7: _channel(7, "mine", 9),
        9: category,
    }
    guild = MagicMock(id=1, channels=list(channels.values()))
    guild.get_channel = channels.get
    author = SimpleNamespace(id=2)
    return FiltersPanel(author, guild, _state(), AutomodPolicy(enabled=True))


async def test_the_server_page_names_every_exception(panel):
    embed = panel.build_embed()
    assert "🟢 🔗 **Invite links** · removes and warns" in embed.description
    assert "the list is still empty" in embed.description
    different = embed.fields[0].value.splitlines()
    assert different[0] == "<#5> allowed: Invite links"
    assert different[1].startswith("<#6> allowed: Invite links, Spam")
    assert different[2] == "📁 Games filtered: Spam"


@pytest.mark.parametrize(
    ("place", "line"),
    [
        (5, "Allowed: chosen here"),
        (6, "Allowed: all message filters skip this channel"),
        (7, "Filtered, like the server"),
    ],
)
async def test_a_place_says_whose_choice_it_is(panel, place, line):
    panel.place = panel.guild.get_channel(place)
    lines = panel.build_embed().description.splitlines()
    assert lines[1] == f"-# {line}"


async def test_a_channel_follows_its_category(panel):
    panel.place = panel.guild.get_channel(7)
    assert "🟢 💬 **Spam**\n-# Filtered, from its category" in panel.build_embed().description


async def test_links_to_this_server_follow_the_invite_links(panel):
    panel.place = panel.guild.get_channel(5)  # invite links are allowed here
    assert "Links to this server**\n-# Allowed, because invite links are allowed here" in (
        panel.build_embed().description
    )
    panel.place = panel.guild.get_channel(7)
    panel.state["choices"].append({"scope": "channel", "id": "7", "filters": {"own_invites": False}})
    text = panel.build_embed().description
    assert "Invite links**\n-# Filtered, like the server" in text
    assert "Links to this server**\n-# Allowed: chosen here" in text


async def test_nothing_looks_on_while_the_main_switch_is_off(panel):
    panel.state["main"] = False
    for place in (None, panel.guild.get_channel(7)):
        panel.place = place
        text = panel.build_embed().description
        assert "⚫ 🔗 **Invite links**" in text and "off" in text


def _click(admin=True):
    interaction = MagicMock()
    interaction.user.guild_permissions = discord.Permissions(administrator=admin)
    interaction.user.id = 2
    interaction.response.send_message = AsyncMock()
    return interaction


def _button(panel, label):
    return next(
        b
        for b in panel.children
        if isinstance(b, discord.ui.Button) and str(b.label).endswith(label)
    )


@pytest.fixture
def saves(monkeypatch):
    choose = AsyncMock(return_value=({}, ""))
    monkeypatch.setattr(message_filters, "choose", choose)
    monkeypatch.setattr(
        message_filters, "server_state", AsyncMock(side_effect=lambda _g: _state())
    )
    monkeypatch.setattr(
        filters_panel.automod_config, "load_policy", AsyncMock(return_value=AutomodPolicy())
    )
    monkeypatch.setattr(filters_panel, "safe_defer", AsyncMock(return_value=True))
    monkeypatch.setattr(filters_panel, "safe_edit", AsyncMock())
    return choose


async def test_a_press_changes_one_filter_in_one_place(panel, saves):
    panel.place, panel.picked = panel.guild.get_channel(5), "invites"
    panel._draw()
    assert _button(panel, "allow").disabled  # they are allowed here already
    await _button(panel, "same as server").callback(_click())
    assert saves.await_args.kwargs == {
        "scope_type": "channel",
        "scope_id": 5,
        "choices": {"invites": None},
    }


async def test_a_place_speaks_about_the_messages_and_the_server_about_the_filter(panel):
    """The owner pressed "On" for a channel because he thought that it allowed links."""

    def words():
        return [str(b.label) for b in panel.children if isinstance(b, filters_panel._ChooseButton)]

    panel.picked = "invites"
    panel._draw()
    assert words() == ["Invite links: on", "Invite links: off"]
    panel.place = panel.guild.get_channel(5)
    panel._draw()
    assert words() == ["Invite links: filter", "Invite links: allow", "Invite links: same as server"]


async def test_somebody_without_rights_changes_nothing(panel, saves):
    panel.place, panel.picked = panel.guild.get_channel(5), "invites"
    panel._draw()
    click = _click(admin=False)
    await _button(panel, "same as server").callback(click)
    saves.assert_not_awaited()
    assert "Only server admins" in click.response.send_message.await_args.args[0]


async def test_a_deleted_channel_is_said_not_saved(panel, saves):
    gone = _channel(77, "gone")
    panel.place, panel.picked = gone, "invites"
    panel._draw()
    await _button(panel, ": allow").callback(_click())
    saves.assert_not_awaited()
    assert "no longer there" in panel.build_embed().description


async def test_the_way_back_to_help_stays_after_a_press(panel, saves):
    back = discord.ui.Button(label="Back to Help", row=4)
    panel.add_item(back)
    panel.place, panel.picked = panel.guild.get_channel(5), "invites"
    for _ in range(3):
        await panel.refresh(_click())
        assert back in panel.children
        assert len(panel.children) == 7  # two lists, three choices, whole server, back


@pytest.mark.parametrize(("place", "label"), [(5, "server"), (7, "category"), (9, "server")])
async def test_the_way_back_names_what_it_goes_back_to(panel, place, label):
    panel.place = panel.guild.get_channel(place)
    panel._draw()
    assert _button(panel, f"Same as {label}")


@pytest.fixture
def writes(saves, monkeypatch):
    from services import settings_mutation

    write = AsyncMock(return_value=SimpleNamespace(projection_committed=True))
    monkeypatch.setattr(settings_mutation.SettingsMutationPipeline, "set_value", write)
    monkeypatch.setattr(settings_mutation, "save_warning", lambda _result: "")
    return write


def _of(panel, kind):
    return next((i for i in panel.children if isinstance(i, kind)), None)


async def test_what_a_filter_does_is_chosen_here(panel, writes):
    panel.picked = "caps"
    panel._draw()
    choice = _of(panel, filters_panel._ActionSelect)
    assert [o.label for o in choice.options if o.default] == ["Caps: removes and warns"]
    choice._values = ["staff"]
    await choice.callback(_click(admin=False))
    writes.assert_not_awaited()
    await choice.callback(_click())
    assert writes.await_args.args[1:4] == ("automod", "caps_action", "staff")


@pytest.mark.parametrize("key", ["own_invites", "pictures"])
async def test_a_filter_without_a_choice_of_its_own_does_not_offer_one(panel, key):
    panel.picked = key
    panel._draw()
    assert _of(panel, filters_panel._ActionSelect) is None


@pytest.fixture
def here(saves, monkeypatch):
    write = AsyncMock(return_value={})
    monkeypatch.setattr(message_filters, "set_values", write)
    return write


async def test_a_channel_can_have_its_own_action_and_numbers(panel, here):
    panel.state["choices"].append(
        {"scope": "channel", "id": "7", "filters": {}, "values": {"spam_count": 12}}
    )
    panel.place, panel.picked = panel.guild.get_channel(7), "spam"
    panel._draw()
    assert _of(panel, filters_panel._StaffButton) is None  # that is for the whole server
    text = panel.build_embed().description
    assert "from its category · Spam: how many messages: 12" in text

    choice = _of(panel, filters_panel._ActionSelect)
    assert [o.value for o in choice.options if o.default] == ["same"]
    choice._values = ["remove"]
    await choice.callback(_click())
    assert here.await_args.kwargs == {
        "scope_type": "channel",
        "scope_id": 7,
        "values": {"spam_action": "remove"},
    }
    panel.state["choices"].append(
        {"scope": "channel", "id": "7", "filters": {}, "values": {"spam_count": 12}}
    )
    modal = filters_panel._NumbersModal(panel, message_filters.BY_KEY["spam"])
    assert {n: b.default for n, b in modal.boxes.items()} == {
        "spam_count": "12",
        "spam_window_seconds": "",
    }
    modal.boxes["spam_count"]._value = ""
    modal.boxes["spam_window_seconds"]._value = "20"
    await modal.on_submit(_click())
    assert here.await_args.kwargs["values"] == {
        "spam_count": None,
        "spam_window_seconds": "20",
    }


async def test_a_filter_that_is_allowed_somewhere_has_nothing_to_set_there(panel):
    panel.place, panel.picked = panel.guild.get_channel(5), "invites"
    panel._draw()
    assert _of(panel, filters_panel._ActionSelect) is None


async def test_the_server_page_names_places_with_their_own_rules(panel):
    panel.state["choices"].append(
        {"scope": "channel", "id": "7", "filters": {}, "values": {"caps_action": "staff"}}
    )
    assert "<#7> own rules: Caps" in panel.build_embed().fields[0].value


async def test_a_server_writes_its_own_line_for_the_member(panel, writes):
    f = message_filters.BY_KEY["invites"]
    modal = filters_panel._NumbersModal(panel, f)
    assert list(modal.boxes) == ["invites_text"]
    modal.boxes["invites_text"]._value = "ask staff first"
    await modal.on_submit(_click())
    assert writes.await_args.args[1:4] == ("automod", "invites_text", "ask staff first")


async def test_the_numbers_are_changed_here_and_only_what_differs_is_saved(panel, writes):
    panel.picked = "spam"
    panel._draw()
    click = _click()
    click.response.send_modal = AsyncMock()
    await _of(panel, filters_panel._NumbersButton).callback(click)
    modal = click.response.send_modal.await_args.args[0]
    assert {n: b.default for n, b in modal.boxes.items()} == {
        "spam_count": str(panel.policy.spam_count),
        "spam_window_seconds": str(panel.policy.spam_window_seconds),
        "spam_text": "",
    }
    modal.boxes["spam_text"]._value = ""
    modal.boxes["spam_count"]._value = "9"
    modal.boxes["spam_window_seconds"]._value = str(panel.policy.spam_window_seconds)
    await modal.on_submit(_click())
    assert [c.args[1:4] for c in writes.await_args_list] == [("automod", "spam_count", "9")]


async def test_a_number_that_can_not_be_is_said_with_its_limits(panel, writes):
    from services.settings_mutation import SettingsValidationError

    writes.side_effect = SettingsValidationError("no")
    await panel.set_numbers(_click(), message_filters.BY_KEY["caps"], {"caps_percent": "900"})
    assert "was not saved" in panel.note and "from 1 to 100" in panel.note


async def test_the_limits_are_those_of_the_settings():
    from cogs.automod.schemas import AUTOMOD_SETTINGS

    specs = {s.name: s for s in AUTOMOD_SETTINGS}
    assert {n for f in message_filters.FILTERS for n in f.numbers} <= LIMITS.keys()
    for name, (low, high) in LIMITS.items():
        specs[name].validator(low), specs[name].validator(high)
        for wrong in (low - 1, high + 1):
            with pytest.raises(ValueError):
                specs[name].validator(wrong)


async def test_staff_are_left_alone_or_filtered_from_here(panel, writes):
    button = _of(panel, filters_panel._StaffButton)
    assert button.label == "Filter staff too"  # they are left alone now
    await button.callback(_click())
    assert writes.await_args.args[1:4] == ("automod", "skip_staff", False)


@pytest.mark.parametrize("key", [None, *message_filters.BY_KEY])
async def test_every_filter_fits_on_the_screen_with_a_way_back(panel, key):
    for place in (None, 7):
        panel.place, panel.picked = place and panel.guild.get_channel(place), key
        panel._draw()
        back = discord.ui.Button(label="Back to Help", row=4)
        panel.add_item(back)
        assert len(panel.to_components()) <= 5
        panel.remove_item(back)


# ── a server's own word lists ───────────────────────────────────────────────


@pytest.fixture
def listed(panel, monkeypatch):
    """The panel of a server with a list that works in one channel."""
    panel.state["filters"].append(
        {
            "key": "list:4", "feature": "word_list", "setting": "list:4_enabled", "emoji": "📃",
            "name": "Spoilers", "about": "Messages with one of its 2 words.", "on": False,
            "action": "remove", "words": ["ending", "twist"], "text": "", "our_text": "ours",
        }
    )
    panel.state["choices"][0]["filters"]["list:4"] = True
    monkeypatch.setattr(panel, "refresh", AsyncMock())
    owner = {name: AsyncMock(return_value=9) for name in ("create", "change", "delete")}
    for name, call in owner.items():
        monkeypatch.setattr(filters_panel.word_lists, name, call)
    panel.picked = "list:4"
    panel._draw()
    return panel, owner


async def test_a_list_stands_between_the_other_filters(listed):
    panel, _ = listed
    said = panel.build_embed().description
    assert "⚫ 📃 **Spoilers**" in said and "Works in <#5>." in said
    for place in (None, 7):
        panel.place = place and panel.guild.get_channel(place)
        panel._draw()
        panel.add_item(discord.ui.Button(label="Back to Help", row=4))
        assert len(panel.to_components()) <= 5
        panel.remove_item(panel.children[-1])


async def test_a_list_is_switched_and_set_through_its_own_owner(listed, writes):
    panel, owner = listed
    await panel.choose(_click(), True)
    assert owner["change"].await_args.args[1:] == (4, {"enabled": True})
    pick = _of(panel, filters_panel._ActionSelect)
    pick._values = ["warn"]
    await pick.callback(_click())
    assert owner["change"].await_args.args[1:] == (4, {"action": "warn"})
    writes.assert_not_awaited()


async def test_a_list_goes_after_the_second_press(listed):
    panel, owner = listed
    await _of(panel, filters_panel._DeleteListButton).callback(_click())
    owner["delete"].assert_not_awaited()
    assert "allowed again" in panel.note
    panel._draw()
    await _of(panel, filters_panel._DeleteListButton).callback(_click())
    assert owner["delete"].await_args.args[1] == 4


async def test_words_are_typed_in_one_window(listed):
    panel, owner = listed
    window = filters_panel._ListModal(panel, panel._by_key("list:4"))
    assert window.words.default == "ending\ntwist"
    window.name._value, window.words._value, window.text._value = "Spoilers", "ending\ntwist", "no"
    await window.on_submit(_click())
    # Untouched words are not sent: somebody else can have added one meanwhile.
    assert owner["change"].await_args.args[2] == {"name": "Spoilers", "member_text": "no"}
    window.words._value = "ending, new"
    await window.on_submit(_click())
    assert owner["change"].await_args.args[2]["words"] == ["ending", " new"]

    new = filters_panel._ListModal(panel)
    new.name._value, new.words._value, new.text._value = "Swearing", "", ""
    await new.on_submit(_click())
    assert panel.picked == "list:9" and "still off" in panel.note


async def test_a_list_too_long_for_discord_keeps_its_words(listed):
    panel, owner = listed
    panel._filter("list:4")["words"] = [f"{n:050d}" for n in range(100)]
    window = filters_panel._ListModal(panel, panel._by_key("list:4"))
    assert window.words is None
    window.name._value, window.text._value = "Spoilers", ""
    await window.on_submit(_click())
    assert "words" not in owner["change"].await_args.args[2] and "website" in panel.note


async def test_somebody_without_rights_makes_no_list(listed):
    panel, owner = listed
    for kind in (filters_panel._NewListButton, filters_panel._EditListButton, filters_panel._DeleteListButton):
        click = _click(admin=False)
        await _of(panel, kind).callback(click)
        click.response.send_modal.assert_not_called()
    assert not any(call.await_count for call in owner.values())

READY = {"key": "scams", "name": "Scams", "about": "Free Nitro.", "words": ["free nitro", "nitro*"]}


async def test_a_ready_made_list_is_shown_before_it_is_saved(listed):
    panel, owner = listed
    panel.state["ready"] = [READY]
    click = _click()
    await _of(panel, filters_panel._NewListButton).callback(click)
    click.response.send_modal.assert_not_called()
    panel._draw()
    assert not any(isinstance(item, filters_panel._ActionSelect) for item in panel.children)
    start = _of(panel, filters_panel._StartSelect)
    assert [option.value for option in start.options] == ["empty", "scams"]

    start._values = ["scams"]
    click = _click()
    click.response.send_modal = AsyncMock()
    panel.refresh.reset_mock()
    panel.refresh.side_effect = lambda _click: click.response.send_modal.assert_awaited_once()
    await start.callback(click)
    window = click.response.send_modal.await_args.args[0]
    assert (window.name.default, window.words.default) == ("Scams", "free nitro\nnitro*")
    owner["create"].assert_not_awaited()  # looking is not saving
    # A fresh menu: Discord sends nothing when the same choice is picked twice.
    panel.refresh.assert_awaited_once_with(click)
    panel._draw()
    assert _of(panel, filters_panel._StartSelect).custom_id != start.custom_id
    panel.refresh.side_effect = None
    window.name._value, window.words._value, window.text._value = "Scams", "free nitro\nnitro*", ""
    await window.on_submit(_click())
    assert owner["create"].await_args.args[1] == {
        "name": "Scams",
        "member_text": "",
        "words": ["free nitro", "nitro*"],
    }
    assert "still off" in panel.note and not panel.starting


async def test_an_empty_list_is_one_of_the_choices(listed):
    panel, _ = listed
    panel.state["ready"], panel.picked, panel.starting = [READY], None, True
    panel._draw()
    start = _of(panel, filters_panel._StartSelect)
    start._values = ["empty"]
    click = _click()
    click.response.send_modal = AsyncMock()
    await start.callback(click)
    window = click.response.send_modal.await_args.args[0]
    assert not window.name.default and not window.words.default
    refused = _click(admin=False)
    refused.response.send_modal = AsyncMock()
    await start.callback(refused)
    refused.response.send_modal.assert_not_awaited()
