"""``announcechannel`` only gives a tick when an announcement can really come."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from cogs.btd6 import _ops_helpers
from services import btd6_ingestion_supervisor, btd6_source_registry
from services import btd6_version_announce as announce


def _channel(**denied):
    given = {"view_channel": True, "send_messages": True, "embed_links": True}
    channel = MagicMock(id=5, mention="<#5>")
    channel.permissions_for.return_value = SimpleNamespace(**{**given, **denied})
    return channel


@pytest.fixture(autouse=True)
def _all_well(monkeypatch):
    monkeypatch.setattr(announce, "set_channel", AsyncMock())
    monkeypatch.setattr(announce, "binding_channel_id", AsyncMock(return_value=None))
    monkeypatch.setattr(btd6_ingestion_supervisor, "is_enabled", lambda: True)
    monkeypatch.setattr(
        btd6_source_registry, "is_source_usable", AsyncMock(return_value=(True, "ok"))
    )


async def test_a_tick_when_everything_is_right():
    reply = await _ops_helpers.set_announce_channel(1, _channel())
    assert reply.startswith("✅")


async def test_names_the_missing_permission_and_still_saves():
    reply = await _ops_helpers.set_announce_channel(1, _channel(send_messages=False))
    assert reply.startswith("⚠️ Saved")
    assert "**Send Messages**" in reply
    assert "Embed Links" not in reply
    announce.set_channel.assert_awaited_once_with(1, 5)


@pytest.mark.parametrize("switch", ["live data", "source"])
async def test_says_when_nobody_looks_for_new_versions(monkeypatch, switch):
    if switch == "live data":
        monkeypatch.setattr(btd6_ingestion_supervisor, "is_enabled", lambda: False)
    else:
        monkeypatch.setattr(
            btd6_source_registry,
            "is_source_usable",
            AsyncMock(return_value=(False, "source_disabled")),
        )
    reply = await _ops_helpers.set_announce_channel(1, _channel())
    assert reply.startswith("⚠️ Saved")
    assert "not looking for new versions" in reply
