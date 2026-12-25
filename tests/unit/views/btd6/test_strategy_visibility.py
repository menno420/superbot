"""Who sees which strategy, the Strategy section of the menu, and list lengths."""

from __future__ import annotations

import os
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import asyncpg
import discord
import pytest
import pytest_asyncio

from cogs.btd6 import _builders
from services import btd6_strategy_mutation as mutation
from services import btd6_strategy_service as service
from utils.db import btd6_strategies as db
from views.btd6 import hub_panels, strategy_browse

_GUILD, _OTHER = 910_001, 910_002


def _person(user_id: int, *, staff: bool = False):
    perms = SimpleNamespace(administrator=False, manage_guild=staff)
    return SimpleNamespace(id=user_id, display_name="Somebody", guild_permissions=perms)


def _row(sid: int = 1, **values):
    return {
        "id": sid,
        "title": "T" * 100,
        "summary": "s" * 500,
        "visibility": "guild",
        "approval_status": "approved",
        "approved_by": "staff",
        "origin_guild_id": _GUILD,
        "current_guild_id": _GUILD,
        "submitted_by": 7,
        **values,
    }


@pytest.mark.parametrize("status", ["draft", "pending", "rejected"])
def test_waiting_and_rejected_are_for_the_writer_and_staff(status):
    row = _row(approval_status=status)

    def sees(person, guild_id=_GUILD):
        return service.may_view(row, guild_id=guild_id, viewer=person)

    assert not sees(_person(1))
    assert sees(_person(7))
    assert sees(_person(1, staff=True))
    assert not sees(_person(1, staff=True), _OTHER)
    assert not sees(None)


def test_approved_is_for_the_server_and_published_for_everybody():
    assert service.may_view(_row(), guild_id=_GUILD, viewer=_person(1))
    assert not service.may_view(_row(), guild_id=_OTHER, viewer=_person(1))
    assert not service.may_view(_row(), guild_id=None, viewer=_person(1))
    public = _row(visibility="published")
    assert service.may_view(public, guild_id=_OTHER, viewer=_person(1))
    public["approval_status"] = "rejected"
    assert not service.may_view(public, guild_id=_OTHER, viewer=_person(1))


async def test_a_member_cannot_open_a_rejected_one(monkeypatch):
    row = _row(approval_status="rejected", title="bad one")
    monkeypatch.setattr(service, "get", AsyncMock(return_value=row))
    answer = await strategy_browse.build_detail_embed(
        1, viewer_guild_id=_GUILD, viewer=_person(1)
    )
    assert isinstance(answer, str)
    assert "bad one" not in answer


# --- the real table ----------------------------------------------------------


@pytest_asyncio.fixture
async def strategies_db():
    if not os.environ.get("DATABASE_URL"):
        pytest.skip("DATABASE_URL unset — real-Postgres integration test skipped (CI)")
    from utils.db import pool

    try:
        await pool.init()
    except (OSError, asyncpg.PostgresError) as exc:
        pytest.skip(f"Postgres unreachable ({type(exc).__name__}) — skipped")
    clean = "DELETE FROM btd6_strategies WHERE origin_guild_id = ANY($1::bigint[])"
    await pool.execute(clean, ([_GUILD, _OTHER],))
    try:
        yield
    finally:
        await pool.execute(clean, ([_GUILD, _OTHER],))
        await pool.close()


async def _send_in(title: str, writer: int = 7) -> int:
    result = await mutation.submit_strategy(
        origin_guild_id=_GUILD, submitter=_person(writer), title=title, summary="text"
    )
    return result.strategy_id


async def test_lists_leave_out_rejected_and_waiting(strategies_db):
    staff = _person(1, staff=True)
    good, bad = await _send_in("good"), await _send_in("bad")
    await _send_in("waiting")
    await mutation.staff_approve_guild(good, staff_actor=staff)
    await mutation.staff_reject(bad, staff_actor=staff)

    async def titles(viewer_id):
        rows = await service.list_for_guild(_GUILD, viewer_id=viewer_id)
        return {row["title"] for row in rows}

    assert await titles(2) == {"good"}
    assert await titles(None) == {"good"}
    assert await titles(7) == {"good", "waiting"}


@pytest.mark.parametrize("path", ["staff_reject", "reject"])
async def test_rejecting_a_published_one_takes_it_out_everywhere(strategies_db, path):
    staff = _person(1, staff=True)
    sid = await _send_in("public")
    await mutation.staff_publish(sid, staff_actor=staff)
    assert sid in {row["id"] for row in await service.list_published()}
    if path == "reject":
        await mutation.reject(sid, actor=staff)
    else:
        await mutation.staff_reject(sid, staff_actor=staff)
    assert sid not in {row["id"] for row in await service.list_published()}
    row = await service.get(sid)
    assert row["visibility"] == "guild"
    assert not service.may_view(row, guild_id=_OTHER, viewer=_person(2))


# --- rejecting, without a database -------------------------------------------


@pytest.mark.parametrize("path", ["staff_reject", "reject"])
async def test_rejecting_ends_sharing(monkeypatch, path):
    update = AsyncMock()
    monkeypatch.setattr(db, "get_strategy", AsyncMock(return_value=_row()))
    monkeypatch.setattr(db, "update_strategy_state", update)
    monkeypatch.setattr(db, "record_strategy_audit", AsyncMock())
    who = {"actor": _person(1)} if path == "reject" else {"staff_actor": _person(1, staff=True)}
    await getattr(mutation, path)(1, **who)
    assert update.await_args.kwargs["visibility"] == "guild"


async def test_the_shared_list_asks_for_approved_only(monkeypatch):
    search = AsyncMock(return_value=[])
    monkeypatch.setattr(db, "search_strategies", search)
    await service.list_published()
    assert search.await_args.kwargs["approval_status"] == "approved"


# --- lengths -----------------------------------------------------------------


async def test_ten_long_strategies_fit_in_a_message(monkeypatch):
    rows = [_row(10**6 + n, approval_status="unpublished") for n in range(10)]
    monkeypatch.setattr(service, "list_for_guild", AsyncMock(return_value=rows))
    text = await _builders.build_strategies_payload(_GUILD, 7)
    assert len(text) <= 2000
    assert len(text.splitlines()) == 10


async def test_the_longest_shared_list_fits_in_an_embed(monkeypatch):
    rows = [_row(10**6 + n, visibility="published") for n in range(25)]
    monkeypatch.setattr(service, "list_published", AsyncMock(return_value=rows))
    embed = await strategy_browse.build_browse_embed(limit=25)
    assert len(embed.fields) == 25
    assert len(embed) <= 6000


# --- the menu ----------------------------------------------------------------


def _click(user=None):
    interaction = MagicMock(spec=discord.Interaction)
    interaction.user = user or _person(2)
    interaction.guild_id = _GUILD
    interaction.response = MagicMock()
    interaction.response.is_done = MagicMock(return_value=True)
    interaction.response.send_modal = AsyncMock()
    interaction.followup = MagicMock()
    interaction.followup.send = AsyncMock()
    return interaction


async def test_the_strategy_section_offers_reading_and_sending_in():
    interaction = _click()
    await hub_panels.open_category(interaction, "strategy")
    view = interaction.followup.send.await_args.kwargs["view"]
    buttons = {item.label: item for item in view.children}
    assert list(buttons) == ["Browse strategies", "Send in a strategy", "My strategies"]
    await buttons["Send in a strategy"].callback(interaction)
    interaction.response.send_modal.assert_awaited_once()


async def test_a_strategy_opens_from_the_list(monkeypatch):
    row = _row(5, visibility="published", title="Easy win")
    monkeypatch.setattr(service, "list_published", AsyncMock(return_value=[row]))
    monkeypatch.setattr(service, "get", AsyncMock(return_value=row))
    interaction = _click()
    await strategy_browse.open_browser(interaction)
    view = interaction.followup.send.await_args.kwargs["view"]
    [menu] = view.children
    menu._values = ["5"]
    await menu.callback(interaction)
    assert "Easy win" in interaction.followup.send.await_args.kwargs["embed"].title


async def test_an_empty_list_has_no_empty_menu(monkeypatch):
    monkeypatch.setattr(service, "list_published", AsyncMock(return_value=[]))
    interaction = _click()
    await strategy_browse.open_browser(interaction)
    assert "view" not in interaction.followup.send.await_args.kwargs
