"""Keep the wizard's saved message usable after a restart.

The wizard and the join card share one saved message pointer.  The wizard's
own buttons stop working when the bot restarts, so its message gets one
restart-safe **Continue setup** button instead of being repainted as the card.
"""

from __future__ import annotations

import logging

import discord

from core.runtime.persistent_views import PersistentView
from services import setup_session
from views.setup.launcher import CARD_BUTTONS, MORE_BUTTONS

logger = logging.getLogger("bot.views.setup.resume")


async def revive_quick_setup(guild: discord.Guild) -> None:
    """Give a quick setup that was open at the update one working button.

    The retired quick setup kept its own saved message, whose step buttons
    stop working when the bot restarts.
    """
    session = await setup_session.resume_session(guild.id)
    if session is None:
        return
    if session.essential_message_id is None or session.setup_channel_id is None:
        return
    channel = guild.get_channel(session.setup_channel_id)
    if not isinstance(channel, discord.TextChannel):
        return
    try:
        message = await channel.fetch_message(session.essential_message_id)
        await message.edit(content=None, embed=paused_embed(), view=WizardResumeView())
    except discord.NotFound:
        pass
    except discord.HTTPException as exc:
        logger.warning("quick setup revive failed in guild=%d: %s", guild.id, exc)
        return  # try again after the next restart
    await setup_session.clear_essential_anchor(guild.id)


def is_wizard_message(message: discord.Message) -> bool:
    """Whether the saved message has buttons and none of them are the card's."""
    ids = {
        getattr(child, "custom_id", None)
        for row in message.components
        for child in getattr(row, "children", ())
    }
    return bool(ids) and not ids & (CARD_BUTTONS | MORE_BUTTONS)


class WizardResumeView(PersistentView):
    STANDARD_NAV = False

    def __init__(self, *, label: str = "Continue setup") -> None:
        super().__init__()
        self._continue.label = label

    @discord.ui.button(
        label="Continue setup",
        emoji="▶",
        style=discord.ButtonStyle.success,
        custom_id="setup_wizard:resume",
    )
    async def _continue(
        self,
        interaction: discord.Interaction,
        button: discord.ui.Button,  # type: ignore[type-arg]
    ) -> None:
        del button
        from cogs.setup._wizard_entry import open_wizard_from_slash

        await open_wizard_from_slash(interaction)


class LegacyResumeView(PersistentView):
    """**Resume setup** buttons posted by the retired quick setup still work."""

    STANDARD_NAV = False

    @discord.ui.button(
        label="Resume setup",
        style=discord.ButtonStyle.success,
        custom_id="essential_setup:resume",
    )
    async def _resume(
        self,
        interaction: discord.Interaction,
        button: discord.ui.Button,  # type: ignore[type-arg]
    ) -> None:
        del button
        from cogs.setup._wizard_entry import open_wizard_from_slash

        await open_wizard_from_slash(interaction)


def paused_embed() -> discord.Embed:
    return discord.Embed(
        title="🛰 SuperBot setup",
        description=(
            "I restarted, so this screen paused. Your prepared changes are kept. "
            "Press **Continue setup** to pick up where you were."
        ),
        color=discord.Color.blurple(),
    )
