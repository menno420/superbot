"""A ticket transcript channel can be switched back to "none".

The config upsert keeps a stored value when it is given ``None``, and all three
places that set the channel passed ``None`` for "none", so once chosen it could
only be changed, never removed.
"""

from __future__ import annotations

import os
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import asyncpg
import discord
import pytest
import pytest_asyncio
from discord.ext import commands

from cogs.ticket_cog import TicketCog
from services import ticket_mutation
from services.ticket_service import TicketConfig
from views.setup import essential_setup as es
from views.tickets import config_panel as cp

# ruff: noqa: S101

AUTHOR = SimpleNamespace(id=99)
STAFF, LOG, OTHER = 5, 21, 22


def _guild(gid: int = 1) -> SimpleNamespace:
    channels = {}
    for cid in (LOG, OTHER):
        ch = MagicMock(spec=discord.TextChannel)
        ch.id, ch.mention, ch.type = cid, f"<#{cid}>", discord.ChannelType.text
        ch.permissions_for.return_value = discord.Permissions.none()
        channels[cid] = ch
    return SimpleNamespace(
        id=gid, name="Test", default_role=MagicMock(), me=None,
        get_channel=channels.get,
        get_role={STAFF: SimpleNamespace(id=STAFF, mention="@Staff")}.get,
    )


def _interaction(guild) -> MagicMock:
    i = MagicMock()
    i.user, i.guild = AUTHOR, guild
    i.response.defer = AsyncMock()
    i.response.send_message = AsyncMock()
    i.response.edit_message = AsyncMock()
    i.response.is_done = MagicMock(return_value=False)
    return i


def _labels(view) -> list[str]:
    return [c.label for c in view.children if isinstance(c, discord.ui.Button)]


async def _click(view, label: str) -> None:
    button = next(c for c in view.children if getattr(c, "label", None) == label)
    await button.callback(_interaction(_guild()))


async def _pick(view, item_cls, channel_id: int) -> None:
    picker = next(c for c in view.children if isinstance(c, item_cls))
    with patch.object(
        type(picker), "values", new=[SimpleNamespace(id=channel_id)], create=True
    ):
        await picker.callback(_interaction(_guild()))


def _stored(gid: int = 1, **values) -> TicketConfig:
    return TicketConfig(**{
        "guild_id": gid, "enabled": True, "staff_role_id": STAFF, "category_id": None,
        "log_channel_id": LOG, "panel_channel_id": None, "panel_message_id": None,
        "max_open_per_user": 1, "ping_staff_on_open": True, **values,
    })


@pytest.fixture
def update():
    with patch("services.ticket_mutation.update_config", new=AsyncMock()) as up:
        yield up


@pytest.fixture
def config():
    with patch(
        "services.ticket_service.get_config", new=AsyncMock(return_value=_stored())
    ) as get:
        yield get


async def _open_panel():
    return (await cp.open_ticket_config_panel(AUTHOR, guild=_guild()))[1]


async def _open_wizard_step():
    flow = es.EssentialFlow(AUTHOR, _guild())
    flow.index = 6
    view = await flow.prepared_view()
    view.complete = AsyncMock()
    return view


# (open the screen, its "none" button, its picker, its save button)
SCREENS = {
    "panel": (
        _open_panel, "No transcript log", cp._LogChannelSelect, "Save changes",
    ),
    "wizard": (
        _open_wizard_step, "Don't save chat logs", es._TranscriptChannelSelect,
        "Save & continue",
    ),
}
each_screen = pytest.mark.parametrize("screen", SCREENS.values(), ids=SCREENS)


@pytest.mark.asyncio
@each_screen
async def test_none_is_saved_as_none(screen, config, update):
    opener, none, _, save = screen
    view = await opener()
    assert "<#21>" in str(view.render().to_dict())
    await _click(view, none)
    assert "<#21>" not in str(view.render().to_dict())
    update.assert_not_awaited()  # picks only take effect once saved
    await _click(view, save)
    assert update.await_args.kwargs["clear_log_channel"] is True
    assert update.await_args.kwargs["log_channel_id"] is None


@pytest.mark.asyncio
@each_screen
async def test_picking_a_channel_after_none_wins(screen, config, update):
    opener, none, picker, save = screen
    view = await opener()
    await _click(view, none)
    await _pick(view, picker, OTHER)
    await _click(view, save)
    assert update.await_args.kwargs["clear_log_channel"] is False
    assert update.await_args.kwargs["log_channel_id"] == OTHER


@pytest.mark.asyncio
@each_screen
async def test_a_screen_that_could_not_load_never_clears(screen, config, update):
    """It shows no channel because it doesn't know, not because there is none."""
    opener, _, _, save = screen
    config.side_effect = OSError("db down")
    view = await opener()
    view.staff_role_id = STAFF
    await _click(view, "Enable tickets" if save == "Save changes" else save)
    assert update.await_args.kwargs["clear_log_channel"] is False


@pytest.mark.asyncio
async def test_auto_create_after_none_wins(config, update):
    view = await _open_panel()
    await _click(view, "No transcript log")
    made = ticket_mutation.TicketChannelResult(True, "made it", channel_id=OTHER)
    i = _interaction(_guild())
    i.followup.send = AsyncMock()
    button = next(c for c in view.children if "Auto" in (getattr(c, "label", "") or ""))
    with patch.object(
        cp.ticket_mutation, "create_log_channel", new=AsyncMock(return_value=made)
    ):
        await button.callback(i)
    await _click(view, "Save changes")
    assert update.await_args.kwargs["clear_log_channel"] is False
    assert update.await_args.kwargs["log_channel_id"] == OTHER


@pytest.mark.asyncio
async def test_the_wizard_offers_none_only_when_a_channel_is_picked(config):
    assert "Don't save chat logs" in _labels(await _open_wizard_step())
    config.return_value = _stored(log_channel_id=None)
    assert "Don't save chat logs" not in _labels(await _open_wizard_step())


def test_the_save_button_says_what_it_does():
    assert "Enable tickets" in _labels(cp.TicketConfigPanelView(AUTHOR))
    on = cp.TicketConfigPanelView(AUTHOR, enabled=True)
    assert "Save changes" in _labels(on) and "Enable tickets" not in _labels(on)
    assert "Save changes" in on.render().description


# ---------------------------------------------------------------- !ticketsetup


async def _parse(text: str):
    """Run discord.py's own argument parsing over ``!ticketsetup @Staff <text>``."""
    command = TicketCog.ticket_setup.copy()
    param = command.clean_params["log_channel"]
    ctx = MagicMock()
    ctx.view = commands.view.StringView(text)
    ctx.message.attachments = []
    ctx.guild, ctx.bot = _guild(), MagicMock()
    return await command.transform(ctx, param, MagicMock())


@pytest.mark.asyncio
@pytest.mark.parametrize("word", ["none", "None", "NONE"])
async def test_the_word_none_is_understood(word):
    assert await _parse(word) == "none"


@pytest.mark.asyncio
async def test_a_mistyped_channel_is_refused_instead_of_ignored():
    with (
        patch.object(
            commands.TextChannelConverter,
            "convert",
            new=AsyncMock(side_effect=commands.ChannelNotFound("lgos")),
        ),
        pytest.raises(commands.BadArgument),
    ):
        await _parse("lgos")


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("argument", "cleared", "said"),
    [("none", True, "not saved"), (None, False, "Tickets enabled")],
)
async def test_typed_setup_clears_only_when_told_to(update, argument, cleared, said):
    ctx = MagicMock()
    ctx.guild, ctx.author, ctx.send = _guild(), AUTHOR, AsyncMock()
    await TicketCog.ticket_setup.callback(
        TicketCog(MagicMock()), ctx, SimpleNamespace(id=STAFF, mention="@Staff"), argument
    )
    assert update.await_args.kwargs["clear_log_channel"] is cleared
    assert said in ctx.send.await_args.args[0]


# ---------------------------------------------------------------- audit + storage


@pytest.mark.asyncio
async def test_the_audit_line_names_the_setting_not_the_flag():
    with (
        patch.object(ticket_mutation, "db", MagicMock()) as db,
        patch.object(ticket_mutation, "_emit_audit", new=AsyncMock()) as audit,
    ):
        db.transaction.return_value.__aenter__ = AsyncMock()
        db.transaction.return_value.__aexit__ = AsyncMock(return_value=False)
        db.ticket_upsert_config = AsyncMock()
        await ticket_mutation.update_config(
            1, 7, enabled=True, log_channel_id=None, clear_log_channel=True
        )
    assert audit.await_args.kwargs["new_value"] == "enabled=True, log_channel_id=none"
    assert db.ticket_upsert_config.await_args.kwargs["clear_log_channel"] is True


GUILD = 9_215_000_000_000_000_044


@pytest_asyncio.fixture
async def pg():
    if not os.environ.get("DATABASE_URL"):
        pytest.skip("DATABASE_URL unset — real-Postgres integration test skipped (CI)")
    from utils.db import pool

    try:
        await pool.init()
    except (OSError, asyncpg.PostgresError) as exc:
        pytest.skip(f"Postgres unreachable ({type(exc).__name__}) — skipped")
    try:
        yield pool
    finally:
        await pool.execute("DELETE FROM ticket_config WHERE guild_id=$1", (GUILD,))
        await pool.close()


@pytest.mark.asyncio
async def test_only_an_explicit_clear_empties_the_stored_channel(pg):
    from utils.db import tickets

    async def stored():
        row = await tickets.ticket_get_config(GUILD)
        return row["log_channel_id"], row["staff_role_id"], row["enabled"]

    await tickets.ticket_upsert_config(GUILD, staff_role_id=STAFF, log_channel_id=LOG)
    await tickets.ticket_upsert_config(GUILD, enabled=False)
    assert await stored() == (LOG, STAFF, False)  # None still means "keep it"
    await tickets.ticket_upsert_config(GUILD, clear_log_channel=True)
    assert await stored() == (None, STAFF, False)
    await tickets.ticket_upsert_config(GUILD, log_channel_id=OTHER)
    assert (await stored())[0] == OTHER
    # "none" beats a channel passed in the same call, on a new row too.
    await tickets.ticket_upsert_config(GUILD, log_channel_id=LOG, clear_log_channel=True)
    assert (await stored())[0] is None
    await pg.execute("DELETE FROM ticket_config WHERE guild_id=$1", (GUILD,))
    await tickets.ticket_upsert_config(GUILD, log_channel_id=LOG, clear_log_channel=True)
    assert (await stored())[0] is None
