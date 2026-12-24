"""Shared Discord presentation for slash commands and AI-panel prompt modals."""

from __future__ import annotations

import io

import discord

from services import ai_gateway

_STATUS_MESSAGES = {
    "disabled": "Image generation is not enabled yet.",
    "pilot_only": "Image generation is currently restricted to the test server and bot owners.",
    "guild_ai_off": "AI is switched off in this server.",
    "invalid_prompt": "Please describe an image in 1–2048 characters.",
    "duplicate": "This request was already received. No second image was generated.",
    "busy": "Another image is being generated. Please try again in a moment.",
    "daily_limit": "The shared daily image budget has been reached. It resets at midnight UTC.",
    "member_limit": "You have reached the daily pilot limit (2 attempts). It resets at midnight UTC.",
    "blocked": "The prompt or generated image did not pass the content safety check.",
    "unavailable": "Image generation or its safety check is temporarily unavailable.",
}


async def submit_image(
    interaction: discord.Interaction,
    profile: ai_gateway.ImageProfile,
    prompt: str,
) -> None:
    """Acknowledge quickly, then render the result privately during the pilot."""
    await interaction.response.defer(ephemeral=True, thinking=True)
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
        await interaction.edit_original_response(
            content=f"**{profile.value.title()} image** · {seconds:.1f}s (including safety checks)",
            attachments=[attachment],
            allowed_mentions=discord.AllowedMentions.none(),
        )
    except discord.HTTPException:
        # Do not generate another image on delivery failure.
        await interaction.edit_original_response(
            content="The image was generated but Discord could not deliver it.",
        )
    finally:
        attachment.close()
        stream.close()


class ImagePromptModal(discord.ui.Modal):
    prompt: discord.ui.TextInput = discord.ui.TextInput(
        label="Describe your image",
        placeholder="Sent to Cloudflare for generation and OpenAI for safety checks.",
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
    if not ai_gateway.pilot_admitted(interaction.guild_id, interaction.user.id):
        await interaction.response.send_message(
            _STATUS_MESSAGES["pilot_only"],
            ephemeral=True,
        )
        return
    await interaction.response.send_modal(ImagePromptModal(profile))
