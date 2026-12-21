"""Confirm step for a ticket transcript log that everyone can read.

A transcript is the full text of a private ticket. Every surface that sets the
transcript log (the ticket config panel, ``!ticketsetup @Role #channel``, the
setup wizard's help-desk step) shows this before saving a channel @everyone can
view: the operator either goes back or says yes on purpose. Nothing is saved
until they do (ChatGPT live test 2026-12-21, P1).
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable

import discord

from views.base import BaseView

_Step = Callable[[discord.Interaction], Awaitable[None]]


def build_public_transcript_embed(warning: str) -> discord.Embed:
    """The question above the confirm buttons (``warning`` names the channel)."""
    return discord.Embed(
        title="Post private tickets in a public channel?",
        description=f"{warning}\n\nNothing has been saved yet.",
        color=discord.Color.orange(),
    )


class PublicTranscriptConfirmView(BaseView):
    """[Use it anyway] / [Go back] — each hands the interaction to its step."""

    # A transient confirmation prompt, not a navigable panel.
    STANDARD_NAV = False

    def __init__(
        self,
        author: discord.Member | discord.User,
        *,
        on_confirm: _Step,
        on_back: _Step,
    ) -> None:
        super().__init__(author, timeout=300)
        self._on_confirm = on_confirm
        self._on_back = on_back

    @discord.ui.button(label="Go back", style=discord.ButtonStyle.primary)
    async def back(
        self,
        interaction: discord.Interaction,
        button: discord.ui.Button,  # type: ignore[type-arg]
    ) -> None:
        await self._on_back(interaction)

    @discord.ui.button(label="Use it anyway", style=discord.ButtonStyle.danger)
    async def confirm(
        self,
        interaction: discord.Interaction,
        button: discord.ui.Button,  # type: ignore[type-arg]
    ) -> None:
        await self._on_confirm(interaction)
