"""Shared Discord presentation for slash commands and AI-panel prompt modals."""

from __future__ import annotations

import io

import discord

from core.runtime.interaction_helpers import safe_defer, safe_followup
from services import ai_gateway

_STATUS_MESSAGES = {
    "disabled": "Image generation is not enabled yet.",
    "guild_restricted": "Image generation is not available in this server.",
    "invalid_request": "This image request is not valid.",
    "guild_ai_off": "AI is switched off in this server.",
    "invalid_prompt": "Please describe an image in 1–2048 characters.",
    "duplicate": "This request was already received. No second image was generated.",
    "busy": "The image queue is full or busy. Please try again in a moment.",
    "daily_limit": "The shared daily image budget has been reached. It resets at midnight UTC.",
    "source_limit": "The shared daily manual image budget has been reached. It resets at midnight UTC.",
    "member_limit": "You have reached your daily image limit (10 attempts). It resets at midnight UTC.",
    "blocked": "The prompt or generated image did not pass the content safety check.",
    "unavailable": "Image generation or its safety check is temporarily unavailable.",
}


async def submit_image(
    interaction: discord.Interaction,
    profile: ai_gateway.ImageProfile,
    prompt: str,
) -> None:
    """Keep the request status private and publish approved images in the channel."""
    if not await safe_defer(interaction, ephemeral=True, thinking=True):
        return
    result = await ai_gateway.execute_image(
        ai_gateway.ImageRequest(
            request_id=interaction.id,
            guild_id=interaction.guild_id,
            user_id=interaction.user.id,
            profile=profile,
            prompt=prompt,
        ),
    )
    if result.image is None or result.status != "success":
        await interaction.edit_original_response(
            content=_STATUS_MESSAGES.get(
                result.status, _STATUS_MESSAGES["unavailable"]
            ),
        )
        return
    image = result.image
    seconds = (result.latency_ms or 0) / 1000
    stream = io.BytesIO(image.data)
    attachment = discord.File(
        stream, filename=f"superbot-{profile.value}.{image.extension}"
    )
    try:
        # Resolve the deferred private response first. Discord otherwise
        # treats the first followup as an edit and preserves its privacy.
        await interaction.edit_original_response(
            content="Image generated. Posting it in this channel..."
        )
        posted = await safe_followup(
            interaction,
            content=f"**{profile.value.title()} image** · {seconds:.1f}s (including safety checks)",
            file=attachment,
            ephemeral=False,
            allowed_mentions=discord.AllowedMentions.none(),
        )
        # Never retry generation or publishing after a delivery error.
        await interaction.edit_original_response(
            content=(
                "Image posted in this channel."
                if posted is not None
                else "The image was generated but Discord could not deliver it."
            )
        )
    finally:
        attachment.close()
        stream.close()


class ImagePromptModal(discord.ui.Modal):
    prompt: discord.ui.TextInput = discord.ui.TextInput(
        label="Describe your image (posted publicly)",
        placeholder="Sent to Cloudflare and OpenAI for safety checks. Image posted here.",
        style=discord.TextStyle.paragraph,
        min_length=1,
        max_length=2048,
    )

    def __init__(self, profile: ai_gateway.ImageProfile) -> None:
        super().__init__(title=f"Imagine — {profile.value.title()}", timeout=180)
        self.profile = profile

    async def on_submit(self, interaction: discord.Interaction) -> None:
        await submit_image(interaction, self.profile, str(self.prompt.value))


async def open_prompt(
    interaction: discord.Interaction, profile: ai_gateway.ImageProfile
) -> None:
    """Gate the modal, then recheck on submission through the gateway."""
    if not ai_gateway.image_guild_admitted(interaction.guild_id):
        await interaction.response.send_message(
            _STATUS_MESSAGES["guild_restricted"],
            ephemeral=True,
        )
        return
    await interaction.response.send_modal(ImagePromptModal(profile))
