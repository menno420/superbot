"""Phase 9i / Track 8 PR 24 — setup summary view tests.

Pins:

* ``build_summary_embed`` handles 3 documented states (no applied
  + clean, applied + clean, applied + drift).
* The Close button disables both buttons and edits the message.
* ``build_summary_snapshot`` swallows a failing
  ``setup_readiness.collect`` and still returns a SummarySnapshot.
"""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from services.setup_session import DriftReport, SetupSession
from views.setup.summary import (
    AppliedRecord,
    SummarySnapshot,
    SummaryView,
    build_summary_embed,
    build_summary_snapshot,
)


def _author():
    import discord

    m = MagicMock(spec=discord.Member)
    m.id = 99
    m.guild = SimpleNamespace(id=1, owner_id=99)
    return m


def _interaction():
    interaction = MagicMock()
    interaction.user = _author()
    interaction.response = MagicMock()
    interaction.response.edit_message = AsyncMock()
    interaction.response.is_done.return_value = False
    interaction.response.defer = AsyncMock(
        side_effect=lambda **_: setattr(
            interaction.response.is_done, "return_value", True
        )
    )
    interaction.followup.send = AsyncMock()
    return interaction


def _session(*, score=85):
    return SetupSession(
        guild_id=1,
        guild_name="x",
        owner_id=99,
        setup_status="complete",
        setup_channel_id=None,
        setup_message_id=None,
        last_readiness_score=score,
        current_step=None,
        delegated_admins=(),
    )


def _drift(has_drift: bool = False):
    return DriftReport(
        has_drift=has_drift,
        score_delta=0,
        prev_score=85,
        current_score=85,
        summary="No drift" if not has_drift else "Drift detected: x.",
    )


# ---------------------------------------------------------------------------
# build_summary_embed states
# ---------------------------------------------------------------------------


def test_summary_embed_no_applied_no_drift_renders_dark_grey():
    embed = build_summary_embed(SummarySnapshot())
    assert "without recording" in (embed.description or "").lower()


def test_summary_embed_no_applied_with_drift_renders_yellow():
    snap = SummarySnapshot(drift=_drift(has_drift=True))
    embed = build_summary_embed(snap)
    drift_field = next((f for f in embed.fields if f.name == "Drift"), None)
    assert drift_field is not None
    assert "Drift detected" in (drift_field.value or "")


def test_summary_embed_applied_and_clean_renders_applied_section():
    snap = SummarySnapshot(
        applied=(
            AppliedRecord(
                subsystem="logging",
                binding_name="mod_channel",
                target_name="mod-log",
                mutation_id="abc123def",
                audit_id=42,
            ),
        ),
        drift=_drift(has_drift=False),
    )
    embed = build_summary_embed(snap)
    applied_field = next(
        (f for f in embed.fields if f.name == "Applied"),
        None,
    )
    assert applied_field is not None
    rendered = applied_field.value or ""
    assert "mod_channel" in rendered
    assert "abc123de" in rendered  # mutation id prefix
    assert "42" in rendered  # audit id


def test_summary_embed_applied_and_drift_keeps_both_sections():
    snap = SummarySnapshot(
        applied=(
            AppliedRecord(
                subsystem="logging",
                binding_name="mod_channel",
                target_name="mod-log",
            ),
        ),
        drift=_drift(has_drift=True),
        extra_notes=("operator overrode default name",),
    )
    embed = build_summary_embed(snap)
    names = {f.name for f in embed.fields}
    assert "Applied" in names
    assert "Drift" in names
    assert "Notes" in names


# ---------------------------------------------------------------------------
# SummaryView
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_summary_view_close_button_disables_and_edits():
    view = SummaryView(_author(), snapshot=SummarySnapshot())
    interaction = _interaction()
    await view._close.callback(interaction)
    interaction.response.edit_message.assert_awaited_once()
    for child in view.children:
        assert getattr(child, "disabled", False) is True


@pytest.mark.asyncio
async def test_summary_view_open_settings_swaps_to_settings_hub():
    """The new handoff button replaces the summary embed/view with the
    Settings Manager hub in place — operators stay anchored to one
    message across the cog transition.
    """
    from views.settings.hub import SettingsHubView

    view = SummaryView(_author(), snapshot=SummarySnapshot())
    interaction = _interaction()
    await view._open_settings.callback(interaction)
    interaction.response.edit_message.assert_awaited_once()
    kwargs = interaction.response.edit_message.await_args.kwargs
    assert isinstance(kwargs.get("view"), SettingsHubView)
    assert kwargs.get("embed") is not None


@pytest.mark.asyncio
async def test_summary_view_open_settings_falls_back_when_hub_unavailable():
    """If SettingsHubView construction blows up the user sees an
    ephemeral fallback pointing at ``!settings`` instead of a crash.
    """
    view = SummaryView(_author(), snapshot=SummarySnapshot())
    interaction = _interaction()
    interaction.response.send_message = AsyncMock()

    with patch(
        "views.settings.hub.SettingsHubView",
        side_effect=RuntimeError("hub down"),
    ):
        await view._open_settings.callback(interaction)

    interaction.response.send_message.assert_awaited_once()
    msg = interaction.response.send_message.await_args.args[0]
    assert "!settings" in msg.lower()


def test_summary_view_has_open_settings_button():
    view = SummaryView(_author(), snapshot=SummarySnapshot())
    labels = {getattr(c, "label", None) for c in view.children}
    assert "Open Settings Manager" in labels
    assert "Close" in labels


# ---------------------------------------------------------------------------
# build_summary_snapshot
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_build_snapshot_swallows_readiness_failure():
    session = _session(score=85)
    guild = MagicMock()
    with patch(
        "services.setup_readiness.collect",
        new_callable=AsyncMock,
        side_effect=RuntimeError("db down"),
    ):
        snap = await build_summary_snapshot(session=session, guild=guild)
    assert isinstance(snap, SummarySnapshot)
    assert snap.drift is not None
    # Drift should default to "no drift" since current_score is None.
    assert snap.drift.has_drift is False


@pytest.mark.asyncio
async def test_build_snapshot_without_guild_skips_collect():
    session = _session(score=85)
    snap = await build_summary_snapshot(session=session, guild=None)
    assert snap.drift is not None
    assert snap.drift.current_score is None


@pytest.mark.asyncio
async def test_build_snapshot_with_guild_uses_collected_score():
    session = _session(score=85)
    guild = MagicMock()
    fake_report = SimpleNamespace(
        percentage=90,
        health_summary={"error": 0, "warn": 0, "info": 0},
        health_findings=(),
    )
    with patch(
        "services.setup_readiness.collect",
        new_callable=AsyncMock,
        return_value=fake_report,
    ):
        snap = await build_summary_snapshot(session=session, guild=guild)
    assert snap.drift is not None
    assert snap.drift.current_score == 90
    assert snap.drift.score_delta == 5
    assert snap.drift.has_drift is True


# ---------------------------------------------------------------------------
# Delete-setup-channel button
# ---------------------------------------------------------------------------


def _session_with_channel(*, channel_id: int = 7000) -> SetupSession:
    return SetupSession(
        guild_id=1,
        guild_name="Test",
        owner_id=99,
        setup_status="complete",
        setup_channel_id=channel_id,
        setup_message_id=8000,
        last_readiness_score=None,
        current_step=None,
        delegated_admins=(),
    )


def test_summary_view_omits_delete_button_without_session():
    view = SummaryView(_author(), snapshot=SummarySnapshot())
    labels = {getattr(c, "label", None) for c in view.children}
    assert "Delete setup channel" not in labels


def test_summary_view_omits_delete_button_when_session_has_no_channel():
    """If the session doesn't track a setup channel, no delete option."""
    session = SetupSession(
        guild_id=1,
        guild_name="Test",
        owner_id=99,
        setup_status="complete",
        setup_channel_id=None,  # no auto-created channel
        setup_message_id=None,
        last_readiness_score=None,
        current_step=None,
        delegated_admins=(),
    )
    view = SummaryView(_author(), snapshot=SummarySnapshot(), session=session)
    labels = {getattr(c, "label", None) for c in view.children}
    assert "Delete setup channel" not in labels


def test_summary_view_includes_delete_button_when_session_has_channel():
    view = SummaryView(
        _author(),
        snapshot=SummarySnapshot(),
        session=_session_with_channel(),
    )
    labels = {getattr(c, "label", None) for c in view.children}
    assert "Delete setup channel" in labels


@pytest.mark.asyncio
async def test_delete_button_opens_confirmation_view():
    """Clicking 'Delete setup channel' surfaces a Confirm/Cancel view
    ephemerally — the deletion only fires after the operator confirms.
    """
    from views.setup.summary import _DeleteSetupChannelConfirmView

    view = SummaryView(
        _author(),
        snapshot=SummarySnapshot(),
        session=_session_with_channel(),
    )
    delete_btn = next(
        c for c in view.children if getattr(c, "label", None) == "Delete setup channel"
    )
    interaction = _interaction()
    interaction.response.send_message = AsyncMock()
    await delete_btn.callback(interaction)
    interaction.response.send_message.assert_awaited_once()
    kwargs = interaction.response.send_message.await_args.kwargs
    assert kwargs.get("ephemeral") is True
    assert isinstance(kwargs.get("view"), _DeleteSetupChannelConfirmView)


@pytest.mark.asyncio
@pytest.mark.parametrize("reason", ["ok", "unauthorized", "delete_failed"])
async def test_confirm_defers_then_checks_authority_and_draft(reason):
    from services.setup_channel import CleanupResult
    from views.setup.summary import _DeleteSetupChannelConfirmView

    confirm_view = _DeleteSetupChannelConfirmView(_author(), channel_id=7000)
    interaction = _interaction()
    interaction.guild = MagicMock(id=1, name="Test")
    interaction.guild_id = 1
    session = _session_with_channel()
    with (
        patch("services.setup_session.resume_session", AsyncMock(return_value=session)),
        patch(
            "services.setup_channel.cleanup_setup_channel_after_completion",
            AsyncMock(return_value=CleanupResult(reason=reason, detail=reason)),
        ) as cleanup,
    ):
        await confirm_view._confirm.callback(interaction)

    interaction.response.defer.assert_awaited_once()
    cleanup.assert_awaited_once_with(interaction.guild, session, actor=interaction.user)
    interaction.followup.send.assert_awaited_once()
    assert interaction.followup.send.await_args.kwargs["content"] == reason
    assert interaction.followup.send.await_args.kwargs["ephemeral"] is True


@pytest.mark.asyncio
async def test_cancel_keeps_channel_unchanged():
    from views.setup.summary import _DeleteSetupChannelConfirmView

    confirm_view = _DeleteSetupChannelConfirmView(_author(), channel_id=7000)
    interaction = _interaction()
    interaction.response.edit_message = AsyncMock()

    await confirm_view._cancel.callback(interaction)

    interaction.response.edit_message.assert_awaited_once()
    content = interaction.response.edit_message.await_args.kwargs.get("content", "")
    assert "cancel" in content.lower() or "unchanged" in content.lower()


@pytest.mark.asyncio
async def test_confirm_does_not_remove_a_different_workspace():
    from views.setup.summary import _DeleteSetupChannelConfirmView

    confirm_view = _DeleteSetupChannelConfirmView(_author(), channel_id=1234)
    interaction = _interaction()
    interaction.guild = MagicMock(id=1, name="Test")
    interaction.guild_id = 1
    with (
        patch(
            "services.setup_session.resume_session",
            AsyncMock(return_value=_session_with_channel()),
        ),
        patch(
            "services.setup_channel.cleanup_setup_channel_after_completion",
            new_callable=AsyncMock,
        ) as cleanup,
    ):
        await confirm_view._confirm.callback(interaction)
    cleanup.assert_not_awaited()
    assert (
        "Nothing was deleted" in interaction.followup.send.await_args.kwargs["content"]
    )


def test_read_only_admin_cannot_delete_a_workspace():
    member = _author()
    member.id = 17
    member.guild_permissions.administrator = True
    view = SummaryView(
        member, snapshot=SummarySnapshot(), session=_session_with_channel()
    )
    labels = {getattr(c, "label", None) for c in view.children}
    assert "Delete setup channel" not in labels
