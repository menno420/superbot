"""The start's pages, by pressing the real buttons."""

from __future__ import annotations

from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import discord
import pytest

from services import adventurer_start as service
from services.adventurer_start_plan import ChannelChange, Preview, Start
from services.character_service import Choice
from utils import characters as c
from views.adventurer_start import button, setup
from views.mining import character_choice

BIG = 10**18  # as long as Discord's ids are
GUILD = SimpleNamespace(
    id=9,
    name="Test",
    me=SimpleNamespace(id=2),
    default_role=SimpleNamespace(id=9),
    channels=[SimpleNamespace(id=BIG + i, name=f"room-{i}") for i in range(300)],
    roles=[SimpleNamespace(id=7, name="Adventurer")],
    get_channel=lambda i: SimpleNamespace(id=i),
    get_role=lambda i: SimpleNamespace(id=i) if i == 7 else None,
)


def _member(admin=True):
    member = MagicMock(spec=discord.Member)
    member.id, member.display_name, member.guild = 5, "Ann", GUILD
    member.guild_permissions = SimpleNamespace(administrator=admin)
    return member


def _press(admin=True):
    return SimpleNamespace(
        user=_member(admin),
        guild=GUILD,
        guild_id=9,
        response=SimpleNamespace(send_message=AsyncMock()),
        edit_original_response=AsyncMock(),
    )


def _button(view, words):
    return next(
        b
        for b in view.children
        if isinstance(b, discord.ui.Button) and words in (b.label or "")
    )


def _labels(view):
    return [b.label for b in view.children if isinstance(b, discord.ui.Button)]


@pytest.fixture
def shown(monkeypatch):
    last = {}

    async def edit(_interaction, **what):
        last.clear()
        last.update(what)
        return True

    for module in (setup, character_choice):
        monkeypatch.setattr(module, "safe_edit", edit)
        monkeypatch.setattr(module, "safe_defer", AsyncMock(return_value=True))
    monkeypatch.setattr(button, "safe_defer", AsyncMock(return_value=True))
    return last


@pytest.fixture
def state(monkeypatch):
    now = {"start": Start(9), "changed": 0}
    monkeypatch.setattr(service, "load", AsyncMock(side_effect=lambda _: now["start"]))
    monkeypatch.setattr(
        service, "changed_count", AsyncMock(side_effect=lambda _: now["changed"])
    )
    return now


@pytest.fixture
def sheet(monkeypatch):
    has = {"changes": 0, "key": "wanderer"}

    async def get(*_, **__):
        return character_choice.character_service.Sheet(
            c.CHARACTERS[has["key"]], (), has["changes"]
        )

    monkeypatch.setattr(character_choice.character_service, "sheet", get)
    monkeypatch.setattr(
        "views.mining.character_panel.build_character_doll", AsyncMock(return_value=None)
    )
    return has


FOUND = Preview(
    changes=(ChannelChange(1001, "mine", ((2, True), (7, True), (9, False))),),
    newcomer_sees=(1002,),
    losing=frozenset({11, 12, 13}),
    losing_bots=1,
    role_id=7,
    start_channel_id=1002,
)


# ---------------------------------------------------------------- the setup page


async def test_an_empty_page_says_it_is_off(state):
    embed, view = await setup.open_start_setup(_member(), GUILD)
    assert "Off" in embed.description and "not chosen" in embed.description
    assert _button(view, "Undo").disabled
    view.to_components()


async def test_a_full_page_fits_and_locks_the_role(state):
    many = tuple(range(1000, 1300))
    state.update(
        start=Start(9, 1000, 7, many[:25], many, is_on=True), changed=len(many)
    )
    embed, view = await setup.open_start_setup(_member(), GUILD)
    assert len(embed.description) < 4096 and "300 channels" in embed.description
    rows = view.to_components()
    assert len(rows) == 5
    assert rows[1]["components"][0]["disabled"]
    assert not rows[3]["components"][0].get("default_values")
    assert "300 chosen" in rows[3]["components"][0]["placeholder"]
    assert not _button(view, "Undo").disabled


async def test_only_administrators_may_press(state):
    _, view = await setup.open_start_setup(_member(), GUILD)
    lost = _press(admin=False)
    assert not await view.interaction_check(lost)
    lost.response.send_message.assert_awaited_once()
    assert await view.interaction_check(_press())


# ---------------------------------------------------------------- the preview


def test_the_preview_says_what_changes_for_whom():
    text = "\n".join(setup.preview_lines(GUILD, FOUND))
    assert "2 members and 1 bot would lose channels" in text
    assert "<#1001>\n-# I can see it, <@&7> can see it, @everyone can't see it" in text
    assert "A newcomer then sees:** <#1002>" in text
    assert "start message goes in <#1002>" in text


async def test_a_long_list_goes_into_a_file_with_names():
    many = tuple(
        ChannelChange(BIG + i, "", ((9, False), (7, i % 2 == 0))) for i in range(300)
    )
    lines = setup.preview_lines(GUILD, replace(FOUND, changes=many))
    embed, file = setup._embed(GUILD, "x", lines, bad=False)
    assert len(embed.description) < 4096
    text = file.fp.read().decode()
    assert "#room-299" in text and "@Adventurer" in text


def test_the_buttons_follow_from_what_was_found():
    member = _member()
    both = _labels(setup.PreviewView(member, GUILD, FOUND))
    assert set(both) == {
        "Give them the role, then change",
        "Change without the role",
        "↩ Back",
    }
    calm = setup.PreviewView(member, GUILD, replace(FOUND, losing=frozenset()))
    assert set(_labels(calm)) == {"Confirm", "↩ Back"}
    wrong = setup.PreviewView(member, GUILD, replace(FOUND, problems=("No.",)))
    assert set(_labels(wrong)) == {"Check again", "↩ Back"}


async def test_a_confirm_counts_once_and_shows_the_page_again(state, shown, monkeypatch):
    apply = AsyncMock(return_value=service.Outcome(True, "✅ The start is on."))
    monkeypatch.setattr(service, "apply", apply)
    view = setup.PreviewView(_member(), GUILD, FOUND)
    press = _button(view, "Give them")
    await press.callback(_press())
    await press.callback(_press())
    apply.assert_awaited_once()
    assert apply.await_args.kwargs["give_role"] is True
    assert "✅ The start is on." in shown["embed"].description
    assert isinstance(shown["view"], setup.StartSetupView)


async def test_a_changed_server_shows_a_new_preview(state, shown, monkeypatch):
    monkeypatch.setattr(
        service, "apply", AsyncMock(return_value=service.Outcome(False, "Changed.", True))
    )
    monkeypatch.setattr(service, "preview", AsyncMock(return_value=FOUND))
    await _button(setup.PreviewView(_member(), GUILD, FOUND), "without").callback(_press())
    assert "Changed." in shown["embed"].description
    assert isinstance(shown["view"], setup.PreviewView)


async def test_undo_asks_first(state, shown, monkeypatch):
    back = replace(
        FOUND,
        changes=(ChannelChange(1001, "mine", ((9, None), (7, None)), restores=True),),
        by_hand=(1003,),
    )
    undo = AsyncMock(return_value=service.Outcome(True, "✅ Undone."))
    monkeypatch.setattr(service, "preview_undo", AsyncMock(return_value=back))
    monkeypatch.setattr(service, "undo", undo)
    state.update(start=Start(9, 1002, 7, is_on=True), changed=1)
    _, view = await setup.open_start_setup(_member(), GUILD)
    await _button(view, "Undo").callback(_press())
    undo.assert_not_awaited()
    text = shown["embed"].description
    assert "Back as it was" in text and "<#1003>" in text
    await _button(shown["view"], "Undo it").callback(_press())
    undo.assert_awaited_once()
    assert "Undone" in shown["embed"].description


# ---------------------------------------------------------------- the button


async def _begin(press):
    await button.AdventurerStartView().begin.callback(press)
    return press.edit_original_response.await_args.kwargs


async def test_the_button_outlives_a_restart():
    view = button.AdventurerStartView()
    assert view.is_persistent() and len(view.children) == 1


async def test_the_button_answers_in_every_state(state, shown, sheet, monkeypatch):
    known = AsyncMock(return_value="You are the Mage already.")
    monkeypatch.setattr(service, "welcome_back", known)
    assert (await _begin(_press()))["content"] == service.CLOSED
    state["start"] = Start(9, is_on=True)
    assert "already" in (await _begin(_press()))["content"]
    known.return_value = None
    assert isinstance(
        (await _begin(_press()))["view"], character_choice.CharacterChoiceView
    )
    known.side_effect = RuntimeError
    press = _press()
    with pytest.raises(RuntimeError):
        await _begin(press)
    assert "press the button again" in press.edit_original_response.await_args.kwargs["content"]


async def test_look_back_stay_and_no_way_into_other_menus(shown, sheet, monkeypatch):
    begin = AsyncMock(return_value=Choice(True, "Your adventure begins!"))
    monkeypatch.setattr(service, "begin", begin)
    member = _member()
    _, view, _ = await character_choice.build_choice(member, 9, starting=True)
    names = {ch.label for ch in c.CHARACTERS.values()}
    assert set(_labels(view)) == names, "only characters"
    await _button(view, "Mage").callback(_press())
    look = shown["view"]
    assert set(_labels(look)) == (names - {"Mage"}) | {
        "Become the Mage (free)",
        "↩ All characters",
    }
    await _button(look, "All characters").callback(_press())
    assert set(_labels(shown["view"])) == names
    await _button(shown["view"], "Wanderer").callback(_press())
    stay = _button(shown["view"], "Stay the Wanderer")
    assert not stay.disabled
    begin.assert_not_awaited()
    await stay.callback(_press())
    await stay.callback(_press())  # a second press on the old screen
    begin.assert_awaited_once()
    assert begin.await_args.args[1] == "wanderer"
    assert not shown["view"].children and "begins" in shown["embed"].description


async def test_a_refused_choice_can_be_made_again(shown, sheet, monkeypatch):
    monkeypatch.setattr(
        service, "begin", AsyncMock(return_value=Choice(False, "Look at the price."))
    )
    sheet["changes"] = 1
    _, view, _ = await character_choice.build_choice(_member(), 9, starting=True)
    await _button(view, "Mage").callback(_press())
    await _button(shown["view"], "Become the Mage (500").callback(_press())
    assert "❌ Look at the price." in shown["embed"].description
    assert _button(shown["view"], "All characters")
