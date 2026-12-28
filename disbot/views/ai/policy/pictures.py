"""Whether the AI may look at pictures and GIFs, for the whole server."""

from __future__ import annotations

import discord

from services import ai_permission_service as limits
from views.ai.policy.server import OpenButton
from views.ai.policy.where import server_decision
from views.base import interaction_is_admin
from views.scope_panel import Choice, InEffect, ScopedSetting, ScopeError

OFF, ON = "off", "on"
_LABELS = {OFF: "Reads text only", ON: "Also looks at pictures and GIFs"}


class SeesPictures(ScopedSetting):
    """Off until an admin chooses: members' pictures leave Discord."""

    title = "🖼️ Pictures and the AI"
    follow_label = "Turn it off"
    audience = "This changes it for the whole server."
    choices = (
        Choice(OFF, _LABELS[OFF], "Pictures are never sent to the AI"),
        Choice(ON, _LABELS[ON], "Uses more AI credit"),
    )

    def check(self, interaction: discord.Interaction) -> None:
        if interaction.guild is None or not interaction_is_admin(interaction):
            raise ScopeError("Only server admins can change this.")

    async def read(self, interaction: discord.Interaction) -> InEffect:
        decision = await server_decision(interaction.guild_id)  # type: ignore[arg-type]
        now = ON if decision.sees_images else OFF
        return InEffect(
            value=_LABELS[now],
            decided_by="the server",
            levels=(("The standard", _LABELS[OFF]), ("The server", _LABELS[now])),
            own=None if now == OFF else now,
            picked=now,
            without=_LABELS[OFF],
            notes=(
                "When on, pictures in a message the bot answers, or in the message "
                "it replies to, are sent to the AI company the bot uses. The bot "
                "keeps no copy. GIFs use a few stills. Visual follow-ups may re-open "
                "your own upload for five minutes. Each new look counts.",
                "Members can request their own avatar or explicitly allow another "
                "member to use theirs once in this channel.",
                f"At most {limits.PICTURES_PER_MEMBER} pictures a day for each "
                f"member and {limits.PICTURES_PER_SERVER} for the server.",
            ),
        )

    async def write(self, interaction: discord.Interaction, own: object | None) -> None:
        from services import ai_policy_mutation as mutation

        try:
            await mutation.set_guild_see_images(
                interaction.guild_id,  # type: ignore[arg-type]
                see_images=own == ON,
                actor=interaction.user,
            )
        except mutation.UnauthorizedAIPolicyMutationError as exc:
            raise ScopeError("Only server admins can change this.") from exc
        except mutation.AIPolicyMutationError as exc:
            raise ScopeError("That could not be saved. Please try again.") from exc

    def extras(self) -> list[discord.ui.Item]:
        return [OpenButton("Back", "↩️", "hub:ai_server")]


__all__ = ["OFF", "ON", "SeesPictures"]
