"""The logging screens: plain words, an on/off way, and no logs that stay empty."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import discord
import pytest

from cogs.logging import panel, provision_view, routes_panel, select_view
from cogs.logging_cog import LoggingCog
from services import server_logging
from views.setup.sections import logging_presets

JARGON = ("Pipeline", "audit", "logging.", "binding", "bound", "scalar", "embed")
DEAD = ["debug", "info", "warning", "error"]


def _interaction():
    interaction = MagicMock()
    interaction.user = MagicMock(spec=discord.Member, id=1)
    interaction.guild.id = 42
    interaction.response.send_message = AsyncMock()
    return interaction


def _bindings(**stored):
    async def get(_gid, _sub, name, **_kw):
        return SimpleNamespace(target_id=stored.get(name), last_updated_at=None)

    return patch("core.runtime.bindings.get_binding", get)


@pytest.mark.parametrize(
    ("kind", "name"), [("mod", "moderation log"), ("events", "server event log"), ("error", "error log")]
)
async def test_the_picker_names_the_log_you_chose(kind, name):
    interaction = _interaction()
    await panel._open_select(interaction, kind=kind)
    text = interaction.response.send_message.await_args.args[0]
    assert f"**{name}**" in text
    assert not any(word in text for word in JARGON)


async def test_logs_nothing_is_sent_to_are_hidden():
    guild = MagicMock(id=42)
    with _bindings():
        kinds = await routes_panel.offered_kinds(guild)
        assert not set(kinds) & set(DEAD)
        assert {"mod", "events", "cleanup", "audit"} <= set(kinds)
        with patch("services.server_logging.resolve_log_channel", AsyncMock(return_value=None)):
            embed = await routes_panel.build_routes_embed(guild)
    text = f"{embed.description} {embed.fields[0].value} {embed.footer.text}"
    assert "Error log" not in text and "Moderation log" in text
    assert not any(word in text for word in ("Pipeline", "logging.", "binding"))
    labels = [o.label for o in routes_panel._RouteSelect(None, kinds).options]
    assert labels[0] == "Moderation log"


async def test_a_stored_choice_stays_visible():
    guild = MagicMock(id=42)
    channel = MagicMock(mention="#old")
    with (
        _bindings(error_channel=5),
        patch("services.server_logging.resolve_log_channel", AsyncMock(return_value=channel)),
    ):
        embed = await routes_panel.build_routes_embed(guild)
    row = next(x for x in embed.fields[0].value.splitlines() if "Error log" in x)
    assert "nothing is sent here yet" in row
    assert "Debug log" not in embed.fields[0].value


@pytest.mark.parametrize("kind", DEAD)
async def test_no_channel_is_made_for_them_any_more(kind):
    interaction = _interaction()
    with patch.object(provision_view, "build_preview_embed", AsyncMock()) as preview:
        await panel._open_provision(interaction, kind=kind)
    preview.assert_not_awaited()
    assert "stays empty" in interaction.response.send_message.await_args.args[0]

    ctx = MagicMock(send=AsyncMock())
    with patch("cogs.logging_cog.launch_private", AsyncMock()) as launch, _bindings():
        cog = LoggingCog(MagicMock())
        await cog.logging_create.callback(cog, ctx, kind)
        await cog.logging_set.callback(cog, ctx, kind)
    launch.assert_not_awaited()
    assert ctx.send.await_count == 2


def test_the_setup_presets_leave_them_out():
    names = {b.binding_name for b in logging_presets._LOGGING_BINDINGS}
    dead = {server_logging._ROUTE_TO_BINDING[k] for k in server_logging.UNUSED_ROUTES}
    assert dead == {f"{k}_channel" for k in DEAD}
    assert not names & dead


async def test_the_panel_leads_to_the_switch():
    view = panel.LoggingPanelView(MagicMock(id=1))
    button = next(c for c in view.children if "Change settings" in (getattr(c, "label", "") or ""))
    assert button.subsystem == "logging"


@pytest.mark.parametrize(
    ("enabled", "channel", "says"),
    [
        (False, None, "logging is off"),
        (True, None, "Set Mod Channel"),
        (True, MagicMock(mention="#log"), "could not post in #log"),
    ],
)
async def test_a_failed_test_says_what_to_do(enabled, channel, says):
    with (
        patch("services.server_logging.is_enabled", AsyncMock(return_value=enabled)),
        patch("services.server_logging.resolve_log_channel", AsyncMock(return_value=channel)),
    ):
        text = await panel.render_test_result(MagicMock(id=1), sent=False)
    assert says in text


@pytest.mark.parametrize(
    ("kind", "says"),
    [("mod", "stops until"), ("cleanup", "goes to the moderation log"), ("role_log", "goes to the server event log")],
)
async def test_clearing_says_where_the_log_goes(kind, says):
    interaction = _interaction()
    with patch(
        "services.binding_mutation.BindingMutationPipeline",
        lambda: SimpleNamespace(clear_binding=AsyncMock()),
    ):
        await select_view._commit_clear(interaction, kind=kind)
    text = interaction.response.send_message.await_args.kwargs["embed"].description
    assert says in text and "legacy" not in text


async def test_saving_a_channel_warns_when_logging_is_off():
    with patch("services.server_logging.is_enabled", AsyncMock(return_value=False)):
        text = await select_view._saved_text(MagicMock(id=1), "mod", "#log")
    assert text.startswith("The moderation log goes to #log.") and "still **off**" in text
