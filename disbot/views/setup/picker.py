"""Keep nested setup selectors on the originating wizard step."""

from __future__ import annotations

import discord

from core.runtime.interaction_helpers import safe_defer, safe_edit, safe_followup
from services import setup_access, setup_session
from views.setup import controls


def step_for(parent: discord.ui.View | None) -> int | None:
    for child in getattr(parent, "children", ()):
        key = getattr(child, "custom_id", None) or ""
        if key.startswith("setup_wizard:back_to_step:"):
            index = key.rsplit(":", 1)[1]
            if index.isdecimal():
                return int(index)
    return None


async def show_picker(
    interaction: discord.Interaction,
    *,
    parent: discord.ui.View | None,
    view: discord.ui.View,
    embed: discord.Embed,
) -> bool:
    from views.setup.wizard_nav import _build_back_to_step_button

    step = step_for(parent)
    if step is None or parent is None:
        await interaction.response.send_message(embed=embed, view=view, ephemeral=True)
        return True
    if parent.is_finished() or not await safe_defer(interaction):
        return False
    controls.inherit(parent, view)
    if step_for(view) is None:
        # ViewStore removes the old view's IDs even after the edit has
        # registered its replacement. Never share Back IDs across levels.
        back = _build_back_to_step_button(step_index=step)
        back.custom_id = f"setup_wizard:back_to_step:{view.id}:{step}"
        view.add_item(back)
    if not await safe_edit(interaction, embed=embed, view=view):
        await safe_followup(
            interaction,
            "I couldn't open this choice. Try again or reopen /setup.",
            ephemeral=True,
        )
        return False
    if parent is not view:
        parent.stop()
    return True


async def can_stage(
    interaction: discord.Interaction, parent: discord.ui.View | None
) -> bool:
    """Recheck delegation after the picker has been open."""
    if step_for(parent) is None:
        return True
    member, guild = interaction.user, interaction.guild
    if guild and isinstance(member, discord.Member) and member.guild.id == guild.id:
        session = await setup_session.resume_session(guild.id)
        if (
            session
            and session.setup_status == "in_progress"
            and setup_access.can_apply_setup(member, session)
            and parent
            and not parent.is_finished()
        ):
            return True
    await safe_followup(
        interaction,
        "This setup choice is no longer available. Reopen /setup.",
        ephemeral=True,
    )
    return False


async def finish_picker(
    interaction: discord.Interaction, picker: discord.ui.View | None
) -> bool:
    if step_for(picker) is None:
        return False
    from views.base import BaseView

    receipt = BaseView(interaction.user, public=False, timeout=300)
    await show_picker(
        interaction,
        parent=picker,
        view=receipt,
        embed=discord.Embed(
            title="Choice saved for review",
            description="Nothing has changed on the server. Go back to continue setup.",
        ),
    )
    return True
