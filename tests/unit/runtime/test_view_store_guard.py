"""An old copy of a screen ends without taking the new copy's buttons."""

from __future__ import annotations

from unittest.mock import MagicMock

import discord
import pytest
from discord.ui.view import ViewStore

from core.runtime import view_store_guard

# ruff: noqa: S101

MESSAGE = 10
BUTTON = (2, "hub:open")


class _Hub(discord.ui.View):
    @discord.ui.button(label="Open", custom_id="hub:open")
    async def open(self, *_):
        pass


@pytest.fixture
def store(monkeypatch):
    monkeypatch.setattr(ViewStore, "remove_view", ViewStore.remove_view)
    view_store_guard.install()
    return ViewStore(MagicMock())


@pytest.mark.parametrize("ending", ["_dispatch_timeout", "stop"])
async def test_the_new_copy_keeps_its_buttons(store, ending):
    old, new = _Hub(), _Hub()
    store.add_view(old, MESSAGE)
    store.add_view(new, MESSAGE)
    getattr(old, ending)()
    assert store._views[MESSAGE][BUTTON].view is new
    assert store._synced_message_views[MESSAGE] is new


async def test_the_last_copy_is_cleaned_up(store):
    old, new = _Hub(), _Hub()
    store.add_view(old, MESSAGE)
    store.add_view(new, MESSAGE)
    old.stop()
    new.stop()
    assert MESSAGE not in store._views
    assert MESSAGE not in store._synced_message_views


def test_the_bot_installs_it():
    from pathlib import Path

    source = Path("disbot/bot1.py").read_text(encoding="utf-8")
    assert "view_store_guard.install()" in source
