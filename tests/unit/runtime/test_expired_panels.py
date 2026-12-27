"""A press on buttons nothing listens to any more gets an answer."""

from __future__ import annotations

import re
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import discord
import pytest

from core.runtime import expired_panels, interaction_router

# ruff: noqa: S101

BUTTON = 2


@pytest.fixture(autouse=True)
def _no_waiting(monkeypatch):
    monkeypatch.setattr(expired_panels, "_GRACE_SECONDS", 0)


def _press(*, views=None, dynamic=None, private=True, done=False, custom_id="abc"):
    i = MagicMock(spec=discord.Interaction)
    i.type = discord.InteractionType.component
    i.custom_id = custom_id
    i.data = {"custom_id": custom_id, "component_type": BUTTON}
    i.message = SimpleNamespace(
        id=10, flags=SimpleNamespace(ephemeral=private, components_v2=False)
    )
    store = SimpleNamespace(_views=views or {}, _dynamic_items=dynamic or {})
    i.client = SimpleNamespace(_connection=SimpleNamespace(_view_store=store))
    i.response = MagicMock(
        is_done=MagicMock(return_value=done),
        edit_message=AsyncMock(),
        send_message=AsyncMock(),
        defer=AsyncMock(),
    )
    i.followup = MagicMock(send=AsyncMock())
    return i


async def test_a_private_page_loses_its_dead_buttons_and_says_why():
    press = _press()
    await interaction_router.dispatch(press)
    press.response.edit_message.assert_awaited_once_with(view=None)
    press.followup.send.assert_awaited_once_with(expired_panels.EXPIRED, ephemeral=True)


async def test_a_public_message_is_left_alone():
    press = _press(private=False)
    await interaction_router.dispatch(press)
    press.response.edit_message.assert_not_awaited()
    press.response.send_message.assert_awaited_once_with(
        expired_panels.EXPIRED, ephemeral=True
    )


@pytest.mark.parametrize(
    ("custom_id", "listening", "warns"),
    [
        ("removed_cog:open", False, True),
        ("event_signup:answer", True, False),  # its own view took the press
        ("ab" * 16, False, False),  # discord.py's random name for a button
    ],
)
async def test_only_a_leftover_named_button_is_logged(
    custom_id, listening, warns, caplog, monkeypatch
):
    monkeypatch.setattr(interaction_router, "_WARNED_UNHANDLED", set())
    views = {None: {(BUTTON, custom_id): object()}} if listening else None
    with caplog.at_level("WARNING", logger="bot.runtime.router"):
        await interaction_router.dispatch(_press(views=views, custom_id=custom_id))
    assert ("Unhandled interaction prefix" in caplog.text) is warns


async def test_random_button_names_share_one_metric_label(monkeypatch):
    metric = MagicMock()
    monkeypatch.setattr(
        interaction_router.metrics, "interaction_unhandled_total", metric
    )
    await interaction_router.dispatch(_press(custom_id="ab" * 16))
    metric.labels.assert_called_once_with(prefix="random")


@pytest.mark.parametrize(
    "case",
    [
        {"views": {10: {(BUTTON, "abc"): object()}}},  # a page that still listens
        {"views": {None: {(BUTTON, "abc"): object()}}},  # a permanent button
        {"dynamic": {re.compile("a.c"): object()}},
        {"done": True},  # its view closed itself, after answering
    ],
)
async def test_a_working_button_is_never_called_expired(case):
    press = _press(**case)
    assert not await expired_panels.answer_if_expired(press, "abc")
    press.response.edit_message.assert_not_awaited()
    press.response.send_message.assert_not_awaited()


async def test_a_double_press_keeps_the_page_that_just_replaced_the_old_one():
    press = _press(views={10: {(BUTTON, "new"): object()}})
    await expired_panels.answer_if_expired(press, "abc")
    press.response.defer.assert_awaited_once()
    press.response.edit_message.assert_not_awaited()


async def test_the_library_still_keeps_its_views_where_we_look():
    """These names are private to discord.py; an update may move them."""
    client = discord.Client(intents=discord.Intents.none())
    store = client._connection._view_store
    view = discord.ui.View()
    view.add_item(discord.ui.Button(label="x", custom_id="abc"))
    store.add_view(view, 10)
    press = _press()
    press.client = client
    assert expired_panels._listening(press, "abc")
    view.stop()
    assert not expired_panels._listening(press, "abc")
    assert isinstance(store._dynamic_items, dict)


async def test_expired_search_names_a_private_way_back():
    press = _press(custom_id="finder:again")
    await interaction_router.dispatch(press)
    press.response.edit_message.assert_awaited_once_with(view=None)
    assert "/help" in press.followup.send.await_args.args[0]
    assert press.followup.send.await_args.kwargs["ephemeral"]


async def test_search_modal_restart_recovery_is_private_and_never_replays_input(caplog):
    from views.finder import FindModal

    modal = FindModal()
    assert modal.custom_id != FindModal().custom_id
    client = discord.Client(intents=discord.Intents.none())
    store = client._connection._view_store
    store.add_view(modal)
    press = _press(custom_id=modal.custom_id)
    press.type = discord.InteractionType.modal_submit
    press.client = client
    press.data = {"custom_id": modal.custom_id, "components": [{"value": "private sample"}]}
    await interaction_router.dispatch(press)
    press.response.send_message.assert_not_awaited()
    modal.stop()
    await interaction_router.dispatch(press)
    press.response.send_message.assert_awaited_once()
    sent = press.response.send_message.await_args
    assert sent.kwargs["ephemeral"] and "/help" in sent.args[0]
    assert "private sample" not in str(sent) + caplog.text
    press.response.edit_message.assert_not_awaited()


@pytest.mark.parametrize("done,custom_id", [(True,"finder:search:abc"), (False,"unrelated:confirm")])
async def test_no_modal_takeover_or_duplicate_ack(done, custom_id):
    press = _press(custom_id=custom_id, done=done)
    press.type = discord.InteractionType.modal_submit
    press.client._connection._view_store._modals = {}
    await interaction_router.dispatch(press)
    press.response.send_message.assert_not_awaited()
