"""Tests for the preset_select setup section.

Pins:

* Registration: slug, order=25, emoji=🎛, success-style button.
* Entry embed combines equivalent supported channel presets.
* Preview embed shows operations + warnings; unknown preset slug
  surfaces an error embed.
* ``_stage_preset`` appends every adapted op via setup_draft, marks
  the session, and reports the resulting pending count.  Partial
  failures appear in the confirmation message.
* DM context rejection.
* The section never calls ``services.setup_operations.apply_operations``.
"""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from services.automation_templates import SERVER_PRESETS
from services.setup_sections import REGISTRY
from views.setup.sections import preset_select


def _interaction(guild_id: int = 1):
    interaction = MagicMock()
    interaction.user = SimpleNamespace(id=99)
    interaction.guild_id = guild_id
    interaction.guild = SimpleNamespace(id=guild_id)
    interaction.response = MagicMock()
    interaction.response.send_message = AsyncMock()
    return interaction


# ---------------------------------------------------------------------------
# Registration
# ---------------------------------------------------------------------------


def test_preset_section_registered_with_expected_slug():
    section = REGISTRY.get("preset_select")
    assert section is not None
    assert section.slug == "preset_select"
    assert section.order == 25
    assert section.customize is preset_select.run
    assert section.emoji == "🎛"


# ---------------------------------------------------------------------------
# Embeds
# ---------------------------------------------------------------------------


def test_entry_combines_equivalent_presets_without_hiding_distinct_options():
    from views.setup.sections import channels

    bindings = [("logging", SimpleNamespace(name="mod_channel", hint=""))]
    with patch.object(channels, "_all_channel_bindings", return_value=bindings):
        assert [o.value for o in preset_select._preset_options()] == ["minimal"]
        assert [f.name for f in preset_select.build_preset_embed().fields] == [
            "Minimal"
        ]
        bindings.append(("economy", SimpleNamespace(name="announce_channel")))
        assert [o.value for o in preset_select._preset_options()] == [
            "minimal",
            "economy",
        ]


@pytest.mark.asyncio
async def test_native_preset_preview_and_picker_preserve_back():
    import discord

    from views.setup.sections import channels

    i = _interaction()
    i.user = MagicMock(spec=discord.Member, id=99, guild=i.guild)
    i.guild.owner_id = 99
    i.response.is_done.return_value = False
    i.response.edit_message = AsyncMock()
    i.response.defer = AsyncMock()
    back = "setup_wizard:back_to_step:2"
    with (
        patch.object(
            channels,
            "_all_channel_bindings",
            return_value=[("logging", SimpleNamespace(name="mod_channel", hint=""))],
        ),
        patch(
            "services.setup_session.resume_session",
            return_value=SimpleNamespace(setup_status="in_progress"),
        ),
    ):
        view = preset_select.PresetSectionView(i.user)
        view.add_item(discord.ui.Button(custom_id=back, row=4))
        view.children[0]._values = ["minimal"]
        await view.children[0].callback(i)
        i.response.defer.assert_awaited_once()
        preview = i.response.edit_message.await_args.kwargs["view"]
        assert view.is_finished()
        from views.setup.picker import step_for

        assert step_for(preview) == 2
        assert back not in [c.custom_id for c in preview.children]
        await preview.children[0].callback(i)
        result = i.response.edit_message.await_args.kwargs
        assert preview.is_finished()
        assert step_for(result["view"]) == 2
        assert preview.children[-1].custom_id != result["view"].children[-1].custom_id
        assert result["embed"].title.endswith("1 destination")
        assert "unsupported" not in result["embed"].description
        i.response.send_message.assert_not_awaited()


def test_preview_embed_shows_operation_count():
    minimal = next(p for p in SERVER_PRESETS if p.slug == "minimal")
    embed = preset_select.build_preview_embed("minimal")
    description = embed.description or ""
    assert f"**{len(preset_select._destinations(minimal))}**" in description


def test_minimal_preview_matches_supported_picker():
    from types import SimpleNamespace

    from views.setup.sections import channels

    with patch.object(
        channels,
        "_all_channel_bindings",
        return_value=[("logging", SimpleNamespace(name="mod_channel", hint=""))],
    ):
        embed = preset_select.build_preview_embed("minimal")
        assert "**1**" in embed.description
        assert channels._destination("logging", "mod_channel") in embed.fields[0].value
        assert "rules" not in str(embed.to_dict()).lower()
        assert "bind_channel" not in str(embed.to_dict())


def test_preview_embed_truncates_long_operation_lists():
    """A preset with >10 ops shows a "+N more" line."""
    # Find the largest bundled preset to drive the truncation path.
    largest = max(SERVER_PRESETS, key=lambda p: len(p.operations))
    if preset_select._needs_channels(largest.slug) or len(largest.operations) <= 10:
        pytest.skip("no bundled preset has >10 operations")
    embed = preset_select.build_preview_embed(largest.slug)
    ops_field = next((f for f in embed.fields if f.name == "Operations"), None)
    assert ops_field is not None
    assert "more" in ops_field.value


def test_preview_embed_surfaces_unknown_preset_as_error():
    embed = preset_select.build_preview_embed("does-not-exist")
    assert "Unknown preset" in (embed.description or "")


# ---------------------------------------------------------------------------
# _stage_preset
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_stale_preset_cannot_stage_after_revocation():
    import discord

    i = _interaction()
    i.user = MagicMock(spec=discord.Member, id=99, guild=i.guild)
    i.guild.owner_id = 20
    view = preset_select._ConfirmPresetView(i.user, preset_slug="minimal")
    with (
        patch("services.setup_session.resume_session", return_value=None),
        patch.object(preset_select, "_stage_preset") as stage,
    ):
        await view.children[0].callback(i)
    stage.assert_not_called()
    assert i.response.send_message.await_args.kwargs["ephemeral"]


@pytest.mark.asyncio
async def test_owner_opens_filtered_picker_once_without_staging_placeholders():
    import discord

    i = _interaction()
    i.user = MagicMock(spec=discord.Member, id=99, guild=i.guild)
    i.guild.owner_id = 99
    i.response.edit_message = AsyncMock()
    view = preset_select._ConfirmPresetView(i.user, preset_slug="minimal")
    with (
        patch("services.setup_session.resume_session", return_value=None),
        patch.object(preset_select, "_stage_preset") as stage,
    ):
        await view.children[0].callback(i)
        await view.children[0].callback(i)
    i.response.edit_message.assert_awaited_once()
    stage.assert_not_called()
    assert (
        "Nothing prepared yet" in i.response.edit_message.await_args.kwargs["content"]
    )


@pytest.mark.asyncio
async def test_custom_preview_has_no_empty_stage_button():
    i = _interaction()
    await preset_select._PresetPickSelect.callback(
        SimpleNamespace(values=["custom"]), i
    )
    kwargs = i.response.send_message.await_args.kwargs
    assert kwargs["ephemeral"] and "view" not in kwargs
    assert "empty" in kwargs["embed"].description


@pytest.mark.asyncio
async def test_stage_preset_appends_every_adapted_op():
    interaction = _interaction()
    minimal_count = len(
        next(p for p in SERVER_PRESETS if p.slug == "minimal").operations,
    )
    with (
        patch(
            "services.setup_draft.append",
            new_callable=AsyncMock,
            return_value=1,
        ) as append_mock,
        patch(
            "services.setup_draft.count",
            new_callable=AsyncMock,
            return_value=minimal_count,
        ),
        patch(
            "services.setup_session.mark_in_progress",
            new_callable=AsyncMock,
        ),
    ):
        await preset_select._stage_preset(interaction, "minimal")
    assert append_mock.await_count == minimal_count
    # Every staged op carries metadata.source = "preset:minimal".
    for call in append_mock.await_args_list:
        op = call.args[0]
        assert call.kwargs["staging_kind"] == "preset"
        assert call.kwargs["section_slug"] == "preset_select"
        assert op.metadata["source"] == "preset:minimal"


@pytest.mark.asyncio
async def test_stage_preset_reports_pending_count_in_confirmation():
    interaction = _interaction()
    with (
        patch(
            "services.setup_draft.append",
            new_callable=AsyncMock,
            return_value=1,
        ),
        patch(
            "services.setup_draft.count",
            new_callable=AsyncMock,
            return_value=7,
        ),
        patch(
            "services.setup_session.mark_in_progress",
            new_callable=AsyncMock,
        ),
    ):
        await preset_select._stage_preset(interaction, "minimal")
    msg = interaction.response.send_message.await_args.args[0]
    assert "Prepared" in msg
    assert "7" in msg  # pending count


@pytest.mark.asyncio
async def test_stage_preset_isolates_per_op_failures():
    """A single append() raise doesn't abort later ops; the
    confirmation message surfaces the partial failure.
    """
    interaction = _interaction()
    call_count = {"n": 0}

    async def flaky_append(op, *, guild_id, actor_id, label, **_):
        call_count["n"] += 1
        if call_count["n"] == 1:
            raise RuntimeError("first one fails")
        return 1

    with (
        patch(
            "services.setup_draft.append",
            new=flaky_append,
        ),
        patch(
            "services.setup_draft.count",
            new_callable=AsyncMock,
            return_value=1,
        ),
        patch(
            "services.setup_session.mark_in_progress",
            new_callable=AsyncMock,
        ),
    ):
        await preset_select._stage_preset(interaction, "minimal")
    msg = interaction.response.send_message.await_args.args[0]
    assert "Failed" in msg or "failed" in msg.lower()


@pytest.mark.asyncio
async def test_stage_preset_rejects_dm_context():
    interaction = MagicMock()
    interaction.user = SimpleNamespace(id=99)
    interaction.guild = None
    interaction.response = MagicMock()
    interaction.response.send_message = AsyncMock()
    with patch("services.setup_draft.append", new_callable=AsyncMock) as append_mock:
        await preset_select._stage_preset(interaction, "minimal")
    append_mock.assert_not_called()


@pytest.mark.asyncio
async def test_stage_preset_rejects_unknown_slug():
    interaction = _interaction()
    with patch("services.setup_draft.append", new_callable=AsyncMock) as append_mock:
        await preset_select._stage_preset(interaction, "garbage-slug")
    append_mock.assert_not_called()
    args = interaction.response.send_message.await_args.args
    assert "Unknown preset" in args[0]


@pytest.mark.asyncio
async def test_stage_preset_does_not_call_apply_operations():
    interaction = _interaction()
    with (
        patch(
            "services.setup_draft.append",
            new_callable=AsyncMock,
            return_value=1,
        ),
        patch(
            "services.setup_draft.count",
            new_callable=AsyncMock,
            return_value=1,
        ),
        patch(
            "services.setup_session.mark_in_progress",
            new_callable=AsyncMock,
        ),
        patch(
            "services.setup_operations.apply_operations",
            new_callable=AsyncMock,
        ) as apply_mock,
    ):
        await preset_select._stage_preset(interaction, "minimal")
    apply_mock.assert_not_called()


# ---------------------------------------------------------------------------
# run()
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_run_rejects_dm_context():
    interaction = MagicMock()
    interaction.user = SimpleNamespace(id=99)
    interaction.guild = None
    interaction.response = MagicMock()
    interaction.response.send_message = AsyncMock()
    await preset_select.run(interaction, MagicMock())
    interaction.response.send_message.assert_awaited_once()
    args = interaction.response.send_message.await_args.args
    assert "server" in args[0].lower()


@pytest.mark.asyncio
async def test_run_sends_preset_panel():
    interaction = _interaction()
    await preset_select.run(interaction, MagicMock())
    interaction.response.send_message.assert_awaited_once()
    kwargs = interaction.response.send_message.await_args.kwargs
    assert kwargs.get("ephemeral") is True
    assert isinstance(kwargs["view"], preset_select.PresetSectionView)
    assert "preset" in kwargs["embed"].title.lower()


@pytest.mark.asyncio
@pytest.mark.parametrize("session", [None, SimpleNamespace(setup_status="complete")])
async def test_old_wizard_preset_cannot_reopen_after_reset_or_completion(session):
    import discord

    i = _interaction()
    i.user = MagicMock(spec=discord.Member, id=99, guild=i.guild)
    i.guild.owner_id = 99
    view = preset_select._ConfirmPresetView(i.user, preset_slug="minimal")
    view.add_item(discord.ui.Button(custom_id="setup_wizard:back_to_step:2", row=4))
    with (
        patch("services.setup_session.resume_session", return_value=session),
        patch("services.setup_draft.append") as append,
    ):
        await view.children[0].callback(i)
        append.assert_not_called()
        assert "ended" in i.response.send_message.await_args.args[0]
