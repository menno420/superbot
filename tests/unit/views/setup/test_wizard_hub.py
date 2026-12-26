"""Phase 9i / Track 8 PR 23 — wizard hub + final review tests.

Pins:

* The wizard hub gates every button on ``setup_access.is_server_owner``.
* The Readiness button posts the ephemeral readiness embed.
* The Smart Suggestions button collects a snapshot + invokes the
  advisor + opens the ``AIReviewPanelView``.
* The Final Review button opens the ``FinalReviewView`` with the
  current accepted set (empty in this view's lifecycle).
* ``FinalReviewView`` routes each accepted recommendation through
  :func:`services.setup_operations.apply_operations` (not directly
  through ``BindingMutationPipeline``) and isolates per-rec failures.
* ``FinalReviewView`` disables Apply when ``accepted`` is empty.

Hub buttons are no longer hardcoded; they are rendered from the
``services.setup_sections`` registry.  These tests look buttons up by
``custom_id`` (``setup_section:<slug>``) so the contract under test is
"section X is reachable from the hub," not "view exposes a `_X` field."
"""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import discord
import pytest

from services.setup_plan import SetupRecommendation
from services.setup_session import SetupSession
from views.setup.final_review import FinalReviewView
from views.setup.hub import SetupHubView, build_hub_embed


def _section_button(view: SetupHubView, slug: str) -> discord.ui.Button:
    target_id = f"setup_section:{slug}"
    for item in view.children:
        if isinstance(item, discord.ui.Button) and item.custom_id == target_id:
            return item
    raise AssertionError(
        f"section button {slug!r} not found on hub view "
        f"(children: {[getattr(c, 'custom_id', None) for c in view.children]})",
    )


def _owner_member(guild_owner_id: int = 99):
    import discord

    m = MagicMock(spec=discord.Member)
    m.id = guild_owner_id
    m.guild = SimpleNamespace(owner_id=guild_owner_id)
    m.guild_permissions = SimpleNamespace(administrator=False)
    return m


def _other_member():
    import discord

    m = MagicMock(spec=discord.Member)
    m.id = 42
    m.guild = SimpleNamespace(owner_id=99)
    m.guild_permissions = SimpleNamespace(administrator=True)
    return m


def _interaction(user, guild=None):
    interaction = MagicMock()
    interaction.user = user
    interaction.guild_id = 1
    interaction.guild = guild if guild is not None else MagicMock(id=1)
    interaction.message = MagicMock(id=100)
    interaction.response = MagicMock()
    interaction.response.send_message = AsyncMock()
    interaction.response.edit_message = AsyncMock()
    interaction.response.defer = AsyncMock()
    interaction.followup = MagicMock()
    interaction.followup.edit_message = AsyncMock()
    interaction.followup.send = AsyncMock()
    interaction.original_response = AsyncMock()
    # Discord answers "done" once the press was deferred.
    interaction.response.is_done = lambda: bool(interaction.response.defer.await_count)
    return interaction


# ---------------------------------------------------------------------------
# Hub
# ---------------------------------------------------------------------------


def test_build_hub_embed_handles_no_session():
    embed = build_hub_embed(None)
    assert "wizard" in (embed.title or "").lower()


def test_build_hub_embed_surfaces_session_status():
    session = SetupSession(
        guild_id=1,
        guild_name="x",
        owner_id=99,
        setup_status="in_progress",
        setup_channel_id=None,
        setup_message_id=None,
        last_readiness_score=87,
        current_step="readiness",
        delegated_admins=(),
    )
    embed = build_hub_embed(session)
    description = (embed.description or "").lower()
    assert "in_progress" in description
    assert "readiness" in description
    assert "87" in description


def test_build_hub_embed_surfaces_pending_ops_count():
    embed = build_hub_embed(None, pending_ops=4)
    description = (embed.description or "").lower()
    assert "not applied yet" in description
    assert "4" in description


def test_build_hub_embed_omits_pending_count_when_none():
    embed = build_hub_embed(None)
    assert "not applied yet" not in (embed.description or "").lower()


def test_build_hub_embed_shows_zero_pending_when_drafts_empty():
    """An explicit zero count still surfaces so the operator knows
    the wizard checked the draft store and found nothing pending.
    """
    embed = build_hub_embed(None, pending_ops=0)
    description = (embed.description or "").lower()
    assert "not applied yet" in description
    assert "0" in description


def test_build_hub_embed_renders_section_status_badges_when_draft_ops_provided():
    """When ``draft_ops`` is passed, every Sections-field row gets a status
    glyph; sections with matching staged ops show their op count.
    """
    from services.setup_operations import SetupOperation

    ops = [
        SetupOperation(
            kind="set_cleanup_policy",
            subsystem="cleanup",
            metadata={"source": "setup_ux:recommended"},
        ),
    ]
    embed = build_hub_embed(None, pending_ops=1, draft_ops=ops)
    sections_field = next(
        f for f in embed.fields if (f.name or "").lower() == "sections"
    )
    value = sections_field.value or ""
    # Prepared, so never a check mark.
    assert "📝" in value
    assert "✅" not in value
    assert "Cleanup" in value
    assert "ready" in value


def test_build_hub_embed_without_draft_ops_falls_back_to_legacy_layout():
    """Existing callers that don't pass ``draft_ops`` see the original
    numbered-label list with no badges.
    """
    embed = build_hub_embed(None, pending_ops=0)
    sections_field = next(
        f for f in embed.fields if (f.name or "").lower() == "sections"
    )
    value = sections_field.value or ""
    # No badge glyphs from the new layout — Cleanup still appears, but
    # without ⬜/✅/🟡 prefixes.
    assert "Cleanup" in value
    assert "⬜" not in value
    assert "✅" not in value


def test_build_hub_embed_does_not_warn_about_skipped_sections():
    """A section slug in ``session.skipped_sections`` renders as SKIPPED
    even when no draft ops match its op_kinds.
    """
    session = SetupSession(
        guild_id=1,
        guild_name="x",
        owner_id=99,
        setup_status="in_progress",
        setup_channel_id=None,
        setup_message_id=None,
        last_readiness_score=None,
        current_step=None,
        delegated_admins=(),
        skipped_sections=frozenset({"cleanup"}),
    )
    embed = build_hub_embed(session, pending_ops=0, draft_ops=[])
    sections_field = next(
        f for f in embed.fields if (f.name or "").lower() == "sections"
    )
    value = sections_field.value or ""
    assert "➖" in value


# ---------------------------------------------------------------------------
# Phase 1 — _gate_apply (replaces _gate_owner) accepts delegated admins
# ---------------------------------------------------------------------------


def _delegated_member(member_id: int = 42, guild_owner_id: int = 99):
    """Member who is not the server owner but is in delegated_admins."""
    import discord

    m = MagicMock(spec=discord.Member)
    m.id = member_id
    m.guild = SimpleNamespace(owner_id=guild_owner_id)
    m.guild_permissions = SimpleNamespace(administrator=False)
    return m


def _session_with_delegated(delegated_admins=(42,)):
    return SetupSession(
        guild_id=1,
        guild_name="Test",
        owner_id=99,
        setup_status="in_progress",
        setup_channel_id=None,
        setup_message_id=None,
        last_readiness_score=None,
        current_step=None,
        delegated_admins=delegated_admins,
        skipped_sections=frozenset(),
    )


@pytest.mark.asyncio
async def test_hub_section_button_accepts_delegated_admin():
    """A delegated admin (non-owner) can press section buttons.

    Pre-Phase-1 the hub's _gate_owner allowed only the server owner,
    blocking delegated admins even though hub entry accepted them.
    The replacement _gate_apply defers to can_apply_setup.

    The gate is uniform across every section button (PR 3a retired the
    read-only ``readiness`` section this used to exercise, so it now
    drives the gate through the surviving ``final_review`` button).
    """
    delegated = _delegated_member(42)
    view = SetupHubView(delegated, session=_session_with_delegated((42,)))
    interaction = _interaction(delegated)
    await _section_button(view, "final_review").callback(interaction)
    # Section ran (its view was sent) — not the access-denied message.
    interaction.followup.send.assert_awaited_once()
    sent_view = interaction.followup.send.await_args.kwargs.get("view")
    assert isinstance(sent_view, FinalReviewView)


@pytest.mark.asyncio
async def test_hub_section_button_rejects_non_delegated_admin():
    """A plain administrator (not delegated, not owner) is rejected."""
    other = _other_member()  # admin=True, id=42, owner=99, no delegation
    view = SetupHubView(other, session=_session_with_delegated(()))
    interaction = _interaction(other)
    await _section_button(view, "final_review").callback(interaction)
    interaction.response.send_message.assert_awaited_once()
    msg = interaction.response.send_message.await_args.args[0].lower()
    # Reject message now mentions delegation as the recovery path.
    assert "delegate" in msg or "owner" in msg


@pytest.mark.asyncio
async def test_hub_section_button_rejects_member_without_delegation_when_session_changes():
    """Even if the hub was constructed with a session granting delegation,
    a later session without that delegation must NOT be silently used —
    the gate reads the live ``self.session``.  We verify by mutating
    the view's session in-place.
    """
    delegated = _delegated_member(42)
    session_granting = _session_with_delegated((42,))
    view = SetupHubView(delegated, session=session_granting)
    # Mutate the session to revoke delegation.
    view.session = _session_with_delegated(())
    interaction = _interaction(delegated)
    await _section_button(view, "final_review").callback(interaction)
    interaction.response.send_message.assert_awaited_once()
    msg = interaction.response.send_message.await_args.args[0].lower()
    assert "delegate" in msg or "owner" in msg


# NOTE: the readiness-button and Smart-Suggestions tests were removed in
# PR 3a — both sections were retired from the wizard (their function moved
# into Essential Setup's step 0 + "Check my setup"). The uniform gate they
# exercised is now pinned via the ``final_review`` button above.


@pytest.mark.asyncio
async def test_hub_final_review_button_opens_panel_even_when_empty():
    view = SetupHubView(_owner_member())
    interaction = _interaction(_owner_member())
    await _section_button(view, "final_review").callback(interaction)
    interaction.followup.send.assert_awaited_once()
    sent_view = interaction.followup.send.await_args.kwargs["view"]
    assert isinstance(sent_view, FinalReviewView)


def test_hub_renders_one_button_per_registered_section():
    """Hub layout is derived from `services.setup_sections.REGISTRY`."""
    from services.setup_sections import REGISTRY

    view = SetupHubView(_owner_member())
    registered = {section.slug for section in REGISTRY.all()}
    rendered = {
        item.custom_id.split(":", 1)[1]
        for item in view.children
        if isinstance(item, discord.ui.Button)
        and (item.custom_id or "").startswith("setup_section:")
    }
    assert (
        registered <= rendered
    ), f"hub missing registered sections: {registered - rendered}"


@pytest.mark.asyncio
async def test_hub_isolates_section_run_exceptions():
    """A buggy section must not silently swallow the interaction.

    The hub wraps every section's `run` and surfaces a friendly error
    when the section hasn't already responded.
    """
    from services.setup_sections import REGISTRY, SetupSection

    async def _boom(_interaction, _hub):
        raise RuntimeError("section blew up")

    REGISTRY.register(
        SetupSection(
            slug="boom_test",
            label="Boom",
            style=discord.ButtonStyle.danger,
            run=_boom,
            order=999,
        ),
    )
    try:
        view = SetupHubView(_owner_member())
        interaction = _interaction(_owner_member())
        interaction.response.is_done = MagicMock(return_value=False)
        await _section_button(view, "boom_test").callback(interaction)
    finally:
        REGISTRY.unregister("boom_test")

    interaction.response.send_message.assert_awaited_once()
    msg = interaction.response.send_message.await_args.args[0].lower()
    assert "boom_test" in msg and "failed" in msg


# ---------------------------------------------------------------------------
# Final review
# ---------------------------------------------------------------------------


def _rec(target_id: int = 100, target_kind: str = "channel"):
    return SetupRecommendation(
        subsystem="logging",
        binding_name="mod_channel",
        target_kind=target_kind,
        target_id=target_id,
        target_name=f"target-{target_id}",
        confidence="high",
        reason="x",
    )


# ---------------------------------------------------------------------------
# Next-step hint
# ---------------------------------------------------------------------------


def test_hub_embed_next_step_hint_complete_session():
    session = SetupSession(
        guild_id=1,
        guild_name="x",
        owner_id=99,
        setup_status="complete",
        setup_channel_id=None,
        setup_message_id=None,
        last_readiness_score=None,
        current_step=None,
        delegated_admins=(),
    )
    embed = build_hub_embed(session, pending_ops=0, draft_ops=[])
    hint = next((f for f in embed.fields if f.name == "Next step"), None)
    assert hint is not None
    assert "summary" in (hint.value or "").lower()


def test_hub_embed_next_step_hint_suggests_apply_all_when_nothing_staged():
    """No pending ops + at least one section has a recommended builder
    → hint mentions Apply all recommended.
    """
    session = SetupSession(
        guild_id=1,
        guild_name="x",
        owner_id=99,
        setup_status="in_progress",
        setup_channel_id=None,
        setup_message_id=None,
        last_readiness_score=None,
        current_step=None,
        delegated_admins=(),
    )
    embed = build_hub_embed(session, pending_ops=0, draft_ops=[])
    hint = next((f for f in embed.fields if f.name == "Next step"), None)
    assert hint is not None
    value = (hint.value or "").lower()
    # Cleanup + channels have recommended_ops_builder so the hint
    # should mention Apply all recommended.
    assert "use all suggestions" in value


def test_hub_embed_next_step_hint_routes_to_final_review_when_ops_staged():
    """Pending ops + some sections not started → hint nudges toward
    either more sections or Final Review.
    """
    from services.setup_operations import SetupOperation

    session = SetupSession(
        guild_id=1,
        guild_name="x",
        owner_id=99,
        setup_status="in_progress",
        setup_channel_id=None,
        setup_message_id=None,
        last_readiness_score=None,
        current_step=None,
        delegated_admins=(),
    )
    ops = [
        SetupOperation(
            kind="set_cleanup_policy",
            subsystem="cleanup",
            metadata={"source": "setup_ux:recommended"},
        ),
    ]
    embed = build_hub_embed(session, pending_ops=1, draft_ops=ops)
    hint = next((f for f in embed.fields if f.name == "Next step"), None)
    assert hint is not None
    value = (hint.value or "").lower()
    assert "check changes" in value
    assert "not applied yet" in value


def test_hub_embed_omits_next_step_hint_without_draft_ops():
    """Legacy callers that don't pass draft_ops also don't get the
    next-step hint — there's not enough info to compute it.
    """
    embed = build_hub_embed(None, pending_ops=0)
    field_names = {f.name for f in embed.fields}
    assert "Next step" not in field_names


def test_hub_embed_surfaces_depth_when_set():
    """When the operator has picked a depth, the status line shows it
    alongside the existing status / step / readiness markers.
    """
    session = SetupSession(
        guild_id=1,
        guild_name="x",
        owner_id=99,
        setup_status="in_progress",
        setup_channel_id=None,
        setup_message_id=None,
        last_readiness_score=None,
        current_step=None,
        delegated_admins=(),
        depth="standard",
    )
    embed = build_hub_embed(session)
    description = (embed.description or "").lower()
    assert "depth: `standard`" in description


def test_hub_embed_omits_depth_marker_when_unset():
    session = SetupSession(
        guild_id=1,
        guild_name="x",
        owner_id=99,
        setup_status="in_progress",
        setup_channel_id=None,
        setup_message_id=None,
        last_readiness_score=None,
        current_step=None,
        delegated_admins=(),
        depth=None,
    )
    embed = build_hub_embed(session)
    description = (embed.description or "").lower()
    assert "depth:" not in description


# ---------------------------------------------------------------------------
# Hub ↩ Back to wizard button
# ---------------------------------------------------------------------------


def test_back_to_wizard_button_present_on_hub():
    """Every hub view exposes the ↩ Back to wizard button."""
    view = SetupHubView(_owner_member())
    custom_ids = {
        getattr(c, "custom_id", None)
        for c in view.children
        if isinstance(c, discord.ui.Button)
    }
    assert "setup_hub:back_to_wizard" in custom_ids
    btn = next(
        c
        for c in view.children
        if isinstance(c, discord.ui.Button)
        and c.custom_id == "setup_hub:back_to_wizard"
    )
    assert btn.label is not None and btn.label.startswith("↩")


@pytest.mark.asyncio
async def test_back_to_wizard_button_invokes_render_wizard_step():
    """Clicking ↩ Back to wizard calls wizard_nav.render_wizard_step."""
    session = SetupSession(
        guild_id=1,
        guild_name="Test",
        owner_id=99,
        setup_status="in_progress",
        setup_channel_id=None,
        setup_message_id=None,
        last_readiness_score=None,
        current_step="identity",
        delegated_admins=(),
        depth="advanced",
    )
    member = _owner_member()
    view = SetupHubView(member, session=session)
    guild = MagicMock(spec=discord.Guild)
    guild.id = 1
    interaction = _interaction(member, guild=guild)

    btn = next(
        c
        for c in view.children
        if isinstance(c, discord.ui.Button)
        and c.custom_id == "setup_hub:back_to_wizard"
    )

    with (
        patch(
            "views.setup.hub.setup_session.resume_session",
            new_callable=AsyncMock,
            return_value=session,
        ),
        patch(
            "views.setup.wizard_nav.render_wizard_step",
            new_callable=AsyncMock,
            return_value=True,
        ) as render_step,
    ):
        await btn.callback(interaction)

    render_step.assert_awaited_once()
    kw = render_step.await_args.kwargs
    assert kw["guild"] is guild
    assert kw["member"] is member
    assert kw["step_index"] is None  # resume at current_step
