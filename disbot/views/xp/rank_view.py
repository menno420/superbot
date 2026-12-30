"""Rank navigation view (S4.2-followup extraction).

``_RankView`` is the ephemeral wrapper around ``!rank`` output that
lets the invoking user flip between "Both / XP / Coins" stat views
via the ``_RankSelect`` dropdown.  Timeout removes the dropdown.
"""

from __future__ import annotations

import asyncio

import discord

from core.runtime.interaction_helpers import safe_defer
from services.xp_helpers import build_rank_response


# Extends discord.ui.View directly (not BaseView): specialized lifecycle —
# an ephemeral nav wrapper with a bespoke on_timeout that disables the
# dropdown AND calls self.stop() to release the view, and no invoker lock
# (the !rank card is shared/read-only), so BaseView's lifecycle is a mismatch.
class _RankView(discord.ui.View):
    """Navigation dropdown for the rank card — lets users switch stat views."""

    def __init__(
        self,
        member: discord.Member,
        guild: discord.Guild,
        current_stat: str,
    ):
        super().__init__(timeout=120)
        self.member = member
        self.guild = guild
        self.message: discord.Message | None = None
        self.add_item(_RankSelect(self, current_stat))

    async def on_timeout(self) -> None:
        if self.message is None:
            return
        for item in self.children:
            item.disabled = True  # type: ignore[attr-defined]
        try:
            await self.message.edit(view=self)
        except Exception:
            pass
        self.stop()


class _RankSelect(discord.ui.Select):
    def __init__(self, rank_view: _RankView, current_stat: str):
        options = [
            discord.SelectOption(
                label="Both (XP & Coins)",
                value="both",
                emoji="📊",
                default=(current_stat == "both"),
            ),
            discord.SelectOption(
                label="XP",
                value="xp",
                emoji="🏆",
                default=(current_stat == "xp"),
            ),
            discord.SelectOption(
                label="Coins",
                value="coins",
                emoji="🪙",
                default=(current_stat == "coins"),
            ),
        ]
        super().__init__(
            placeholder="Switch stat view…",
            options=options,
            min_values=1,
            max_values=1,
        )
        self._rank_view = rank_view
        self._edit_lock = asyncio.Lock()

    async def _redact_if_hidden(self, interaction: discord.Interaction) -> bool:
        from services import score_service

        if self._rank_view.member.id not in await score_service.hidden_members(
            self._rank_view.guild.id, "xp"
        ):
            return False
        self._rank_view.stop()  # or its timer puts the menu back
        await interaction.edit_original_response(
            embed=discord.Embed(description="This rank is private."),
            view=None,
            attachments=[],
        )
        return True

    async def callback(self, interaction: discord.Interaction) -> None:
        # Discord reuses the select. Capture this press before another arrives.
        stat = self.values[0]
        if not await safe_defer(interaction):
            return
        # A slow visible edit must finish before a subsequent redaction.
        async with self._edit_lock:
            if self._rank_view.is_finished() or await self._redact_if_hidden(
                interaction
            ):
                return
            embed, card = await build_rank_response(
                self._rank_view.member,
                self._rank_view.guild,
                stat,
                viewer=interaction.user,
            )
            # Anyone can use this selector. Recheck the subject, not the viewer,
            # after rendering and before replacing the shared attachment.
            if await self._redact_if_hidden(interaction):
                return
            if self._rank_view.is_finished():
                return
            for opt in self.options:
                opt.default = opt.value == stat
            # Re-render on toggle (the "image is the screen, controls re-render it"
            # grammar): pass attachments explicitly so the new card replaces the
            # old one, or clears it ([]) on a Pillow-less embed-only fallback.
            await interaction.edit_original_response(
                embed=embed,
                view=self.view,
                attachments=[card] if card is not None else [],
            )
