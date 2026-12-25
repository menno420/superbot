"""The **Join** button under the sign-up of a tournament.

It lives until the tournament starts, which takes the button away.
"""

from __future__ import annotations

from typing import Protocol

import discord

from core.runtime.interaction_helpers import safe_defer, safe_followup


class SignUp(Protocol):
    async def join(self, user: discord.Member) -> tuple[bool, str]: ...


class _RpsRegistrationView(discord.ui.View):
    def __init__(self, tournament: SignUp) -> None:
        super().__init__(timeout=None)
        self.tournament = tournament

    @discord.ui.button(
        label="Join Tournament",
        style=discord.ButtonStyle.green,
        emoji="✅",
    )
    async def join_btn(self, interaction: discord.Interaction, _: discord.ui.Button):
        await answer_join(interaction, self.tournament)


async def answer_join(interaction: discord.Interaction, tournament: SignUp) -> None:
    """Sign the presser up and tell them privately how that went."""
    if not await safe_defer(interaction, ephemeral=True, thinking=True):
        return
    _, text = await tournament.join(interaction.user)  # type: ignore[arg-type]
    await safe_followup(interaction, text, ephemeral=True)
