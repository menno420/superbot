"""Setup-wizard anchor navigation helpers.

Single owner of two operations on the durable workspace anchor:

* :func:`render_wizard_step` — rebuild the wizard embed + view at a
  given step (or at ``session.current_step``) and edit the clicked
  interaction's anchor in place.
* :func:`render_step_detail` — swap the wizard anchor into a section's
  detail mode by calling the section's ``detail_embed_builder`` and
  ``detail_view_builder`` and injecting an ``↩ Back to step`` button
  that re-runs :func:`render_wizard_step` at the originating step.

Both functions go through
:func:`core.runtime.interaction_helpers.safe_edit` so the anchor
message id is preserved. The durable-anchor first-post and the
persisted ``setup_message_id`` row are owned by
:func:`views.setup.wizard.open_setup_workspace`; nothing in this
module clears or rewrites the session row's anchor id.

Callgraph note: detail builders are stored as attributes on a frozen
``SetupSection`` dataclass and invoked via
``await section.detail_embed_builder(...)``. CodeGraph cannot see
these as edges from this module to e.g.
``views.setup.sections.channels.build_channels_embed``. When
reviewing dead-code claims for section builder helpers, grep-verify.

Row layout: ``render_step_detail`` injects the Back button on
``row=4``. Section ``detail_view_builder`` implementations must keep
rows 0–3 free for their own components (selects, buttons).
"""

from __future__ import annotations

import asyncio
import logging
from time import perf_counter
from uuid import uuid4

import discord

from core.runtime.interaction_helpers import safe_defer, safe_edit, safe_followup
from services import setup_draft, setup_session
from services.setup_sections import SetupSection
from services.setup_session import SetupSession
from views.setup import controls

logger = logging.getLogger("bot.views.setup.wizard_nav")


async def _refresh_session(
    guild_id: int, fallback: SetupSession | None
) -> SetupSession | None:
    try:
        return await setup_session.resume_session(guild_id) or fallback
    except Exception:
        logger.exception("wizard_nav.render_wizard_step: resume failed")
        return fallback


async def _remember(session: SetupSession | None, section: SetupSection) -> None:
    if session is not None:
        try:
            await setup_session.remember_step(session, section.slug)
        except Exception:
            logger.exception("Could not save setup position for %s", section.slug)


async def render_wizard_step(
    interaction: discord.Interaction,
    *,
    guild: discord.Guild,
    member: discord.Member,
    session: SetupSession | None,
    step_index: int | None = None,
) -> bool:
    """Rebuild the wizard anchor at ``step_index`` and edit it in place.

    When ``step_index`` is ``None`` the step is resolved from
    ``session.current_step`` via the wizard's existing
    ``_step_index_for`` helper. The session is refreshed from the DB
    so depth changes and skipped/acknowledged updates are reflected.

    Returns ``True`` on a successful anchor edit.
    """
    from views.setup.wizard import (
        _WIZARD_TITLE,
        LinearWizardView,
        _current_step_embed,
        _load_step_rows,
        _resolve_sections,
        _step_index_for,
    )

    start = perf_counter()
    if not await safe_defer(interaction):
        return False
    deferred = perf_counter()
    session, draft_rows = await asyncio.gather(
        _refresh_session(guild.id, session), _load_step_rows(guild.id)
    )
    loaded = perf_counter()

    sections = _resolve_sections(session)
    if step_index is None:
        step_index = _step_index_for(session, sections)
    if sections:
        if step_index < 0:
            step_index = 0
        elif step_index >= len(sections):
            step_index = len(sections) - 1
    else:
        step_index = 0

    if sections:
        embed = await _current_step_embed(
            guild,
            session=session,
            section=sections[step_index],
            step_index=step_index,
            total_steps=len(sections),
            draft_rows=draft_rows,
        )
    else:
        embed = discord.Embed(
            title=_WIZARD_TITLE,
            description=(
                "No setup sections are available for this depth. "
                "Pick a different depth via `/setup-depth`."
            ),
            color=discord.Color.dark_grey(),
        )

    view = LinearWizardView(
        member,
        session=session,
        sections=sections,
        step_index=step_index,
    )

    controls.track(view, member)
    rendered = perf_counter()
    ok = await safe_edit(interaction, embed=embed, view=view)
    finished = perf_counter()
    if ok and sections:
        await _remember(session, sections[step_index])
    if finished - start >= 1:
        logger.info(
            "Slow setup navigation step=%s defer_ms=%.0f read_ms=%.0f render_ms=%.0f edit_ms=%.0f ok=%s",
            sections[step_index].slug if sections else "none",
            (deferred - start) * 1000,
            (loaded - deferred) * 1000,
            (rendered - loaded) * 1000,
            (finished - rendered) * 1000,
            ok,
        )
    return ok


async def render_step_detail(
    interaction: discord.Interaction,
    *,
    guild: discord.Guild,
    member: discord.Member,
    session: SetupSession | None,
    section: SetupSection,
    step_index: int,
) -> bool:
    """Swap the wizard anchor to ``section``'s detail embed + view.

    Calls ``section.detail_embed_builder`` and
    ``section.detail_view_builder`` (both required for wizard-native
    Customize), injects an ``↩ Back to step`` button on row 4, then
    edits the anchor in place. The Back button restores the wizard
    view at ``step_index``.

    Returns ``True`` when the anchor was edited successfully.
    """
    if section.detail_embed_builder is None or section.detail_view_builder is None:
        logger.error(
            "wizard_nav.render_step_detail: section %s missing detail builders",
            section.slug,
        )
        return False

    if not await safe_defer(interaction):
        return False

    try:
        draft_rows = await setup_draft.list_rows(guild.id)
    except Exception:
        logger.exception("wizard_nav.render_step_detail: list_rows failed")
        draft_rows = []

    try:
        embed = await section.detail_embed_builder(
            guild,
            session=session,
            draft_rows=draft_rows,
        )
    except Exception:
        logger.exception(
            "wizard_nav.render_step_detail: detail_embed_builder failed (slug=%s)",
            section.slug,
        )
        return False

    try:
        view = section.detail_view_builder(
            member,
            section=section,
            guild=guild,
            session=session,
        )
    except Exception:
        logger.exception(
            "wizard_nav.render_step_detail: detail_view_builder failed (slug=%s)",
            section.slug,
        )
        return False

    controls.track(view, member)
    back_button = _build_back_to_step_button(step_index=step_index)
    try:
        view.add_item(back_button)
    except Exception:
        logger.exception(
            "wizard_nav.render_step_detail: add_item(back_button) failed (slug=%s)",
            section.slug,
        )
        return False

    ok = await safe_edit(interaction, embed=embed, view=view)
    if ok:
        await _remember(session, section)
    return ok


def _build_back_to_step_button(*, step_index: int) -> discord.ui.Button:
    """Build the row-4 Back button injected into every step-detail view."""
    button: discord.ui.Button = discord.ui.Button(  # type: ignore[var-annotated]
        label="↩ Back to step",
        style=discord.ButtonStyle.secondary,
        custom_id=f"setup_wizard:back_to_step:{uuid4().hex}:{step_index}",
        row=4,
    )

    async def _callback(interaction: discord.Interaction) -> None:
        guild = interaction.guild
        member = interaction.user
        if guild is None or not isinstance(member, discord.Member):
            await interaction.response.send_message(
                "Use this from inside the server.",
                ephemeral=True,
            )
            return
        ok = await render_wizard_step(
            interaction,
            guild=guild,
            member=member,
            session=None,
            step_index=step_index,
        )
        if ok and button.view is not None:
            button.view.stop()
        if not ok:
            await safe_followup(
                interaction,
                "I could not restore this step. Reopen /setup to continue.",
                ephemeral=True,
            )

    button.callback = _callback  # type: ignore[method-assign]
    return button


__all__ = [
    "render_step_detail",
    "render_wizard_step",
]
