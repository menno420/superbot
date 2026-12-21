"""**🔎 Test image scanning** — one tap to prove image moderation really runs.

Image moderation fails open: a missing or refused OpenAI key lets every image
through and only writes a log line, so an owner could switch it on and never
learn that nothing is being scanned.  This button runs
:func:`services.image_moderation_service.run_self_test` (one harmless generated
image through the real classifier) and answers privately with the result.
"""

from __future__ import annotations

import discord

from core.runtime.interaction_helpers import safe_defer
from core.runtime.permission_checks import member_has_perms_or_owner

TEST_BUTTON_LABEL = "🔎 Test image scanning"


class ImageScanTestButton(discord.ui.Button):
    """Runs the image-moderation self-test (Manage Server only)."""

    def __init__(self, *, row: int | None = None) -> None:
        super().__init__(
            label=TEST_BUTTON_LABEL,
            style=discord.ButtonStyle.secondary,
            row=row,
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        if not member_has_perms_or_owner(interaction.user, manage_guild=True):
            await interaction.response.send_message(
                "❌ Only server managers can run the image-scanning test.",
                ephemeral=True,
            )
            return
        await safe_defer(interaction, ephemeral=True, thinking=True)
        from services import image_moderation_service

        result = await image_moderation_service.run_self_test()
        await interaction.followup.send(result.message, ephemeral=True)


def add_scan_test_button(view: discord.ui.View) -> discord.ui.View:
    """Append the test button to ``view`` and return it."""
    view.add_item(ImageScanTestButton())
    return view


__all__ = ["TEST_BUTTON_LABEL", "ImageScanTestButton", "add_scan_test_button"]
