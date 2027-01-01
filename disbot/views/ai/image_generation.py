"""Shared Discord presentation for slash commands and AI-panel prompt modals."""

from __future__ import annotations

import contextlib
import io
import logging
from datetime import datetime, time, timedelta, timezone

import discord

from core.runtime import tasks, usage
from core.runtime.ai import image_budget
from core.runtime.interaction_helpers import safe_defer
from services import ai_conversation_service, ai_gateway
from services.adventure.modes import asked_picture_level
from services.adventure.places import place_id

logger = logging.getLogger("bot.views.ai.image_generation")

_STATUS_MESSAGES = {
    "disabled": "Image generation is not enabled yet.",
    "guild_restricted": "Image generation is not available in this server.",
    "invalid_request": "This image request is not valid.",
    "guild_ai_off": "AI is switched off in this server.",
    "low_level": "Portraits are for members from level 5 in this server.",
    "invalid_prompt": "Please describe an image in 1–2048 characters.",
    "duplicate": "This request was already received. No second image was generated.",
    "busy": "The image queue is full or busy. Please try again in a moment.",
    "monthly_limit": "The image budget of this month has been used up. It starts again on the first day of next month.",
    "server_limit": "This server has used its share of today's images. {resets}",
    "daily_limit": "The shared daily image budget has been reached. {resets}",
    "source_limit": "The shared daily manual image budget has been reached. {resets}",
    "blocked": "The safety check refused this picture.",
    "unavailable": "Image generation or its safety check is temporarily unavailable.",
}


_WHY_REFUSED = {
    "description": (
        "The safety check refused this description, so no picture was made. It stops "
        "blood and gore, nudity and anything sexual, hate, and self-harm. "
        "Try other words."
    ),
    "fight": (
        "The safety check refused this description, so no picture was made. It reads "
        "like violence between real people. A fantasy fight without blood is fine: "
        "say who fights, like a knight and a dragon."
    ),
    "person": (
        "I only draw characters that are clearly made up, so no picture was made. Not "
        "real people (also not you or a friend), not characters from films, games or "
        "books, and no children. Describe someone of your own, like a fox with a "
        "green cape."
    ),
    "picture": (
        "The picture was made, but it did not pass the safety check, so nobody gets "
        "to see it. Your description was fine: try again, or say it a little "
        "differently."
    ),
    "maker": (
        "The picture maker did not take this description. That happens with harmless "
        "ones too. Try other words, or add a few more."
    ),
}
_COUNTS_TOO = " It does count as one of your pictures today."


_UNDELIVERED = "The image was generated but Discord could not deliver it."


def _resets() -> str:
    """When the day starts again, in the reader's own time."""
    tomorrow = datetime.now(tz=timezone.utc).date() + timedelta(days=1)
    midnight = datetime.combine(tomorrow, time.min, tzinfo=timezone.utc)
    return f"It starts again <t:{int(midnight.timestamp())}:R>."


def denial(result: ai_gateway.ImageResult) -> str:
    """Why there is no picture, in words for the person who asked."""
    status = result.status
    if status != "success" and result.refused in _WHY_REFUSED:
        return _WHY_REFUSED[result.refused] + _COUNTS_TOO
    if status == "member_limit":
        most = image_budget.current().member_images
        return (
            f"You have made your {most} pictures of today. Refused ones count too. "
            f"{_resets()}"
        )
    text = _STATUS_MESSAGES.get(status, _STATUS_MESSAGES["unavailable"])
    return text.replace("{resets}", _resets())


def _can_post_images(
    permissions: discord.Permissions, channel: discord.abc.Messageable
) -> bool:
    if permissions.administrator:
        return True
    may_send = (
        permissions.send_messages_in_threads
        if isinstance(channel, discord.Thread)
        else permissions.send_messages
    )
    return may_send and permissions.attach_files


def _posting_problem(
    channel: object, member: discord.Permissions, bot: discord.Permissions
) -> str | None:
    """Why no image may be posted here, before anything is spent on one.

    The bot posts with its own rights, so without this check a member could
    get a picture into a channel where they may not post one themselves.
    """
    if not isinstance(channel, discord.abc.Messageable):
        return "Images can only be posted in a messageable channel."
    if not _can_post_images(member, channel):
        return "You need permission to send messages and attach files in this channel."
    if not _can_post_images(bot, channel):
        return "I can't post images here. I need to send messages and attach files."
    return None


def _plain(name: str) -> str:
    """A name as text: no formatting, no mention and no link preview."""
    name = " ".join(name.split()).replace("://", ":\u200b//")
    return discord.utils.escape_mentions(discord.utils.escape_markdown(name))


def _requester(user: discord.User | discord.Member) -> str:
    """Who asked, for members and moderators; the username can't be imitated."""
    if user.display_name == user.name:
        return _plain(user.name)
    return f"{_plain(user.display_name)} (`@{user.name}`)"


async def submit_image(
    interaction: discord.Interaction,
    profile: ai_gateway.ImageProfile,
    prompt: str,
) -> None:
    """Keep the request status private and publish approved images in the channel."""
    if not await safe_defer(interaction, ephemeral=True, thinking=True):
        return
    channel = interaction.channel
    problem = _posting_problem(
        channel, interaction.permissions, interaction.app_permissions
    )
    if problem is not None or not isinstance(channel, discord.abc.Messageable):
        usage.record(
            "budget",
            "image.permission",
            "denied",
            scope=usage.discord_scope(interaction.id, interaction.guild_id),
            unique=True,
        )
        await interaction.edit_original_response(content=problem)
        return
    result = await ai_gateway.execute_image(
        ai_gateway.ImageRequest(
            request_id=interaction.id,
            guild_id=interaction.guild_id,
            user_id=interaction.user.id,
            profile=profile,
            prompt=prompt,
            level=await asked_picture_level(
                interaction.guild_id or 0, place_id(channel)
            ),
            channel_id=place_id(channel),
        ),
    )
    if result.image is None or result.status != "success":
        await interaction.edit_original_response(content=denial(result))
        return
    with usage.bind(usage.discord_scope(interaction.id, interaction.guild_id)):
        posted = await _publish(channel, interaction.user, profile, result)
    # Never retry generation or publishing after a delivery error.
    await interaction.edit_original_response(
        content="Image posted in this channel." if posted else _UNDELIVERED
    )


async def _publish(
    channel: discord.abc.Messageable,
    user: discord.User | discord.Member,
    profile: ai_gateway.ImageProfile,
    result: ai_gateway.ImageResult,
) -> discord.Message | None:
    """Post an approved image as a message of its own, with who asked for it.

    It has no reference to a private interaction, so it stays whole for everybody.
    """
    image = result.image
    if image is None:
        return None
    seconds = (result.latency_ms or 0) / 1000
    stream = io.BytesIO(image.data)
    attachment = discord.File(
        stream, filename=f"superbot-{profile.value}.{image.extension}"
    )
    try:
        with usage.observe("delivery", f"image.{profile.value}", unique=True):
            posted = await channel.send(
                content=(
                    f"**{profile.value.title()} image** · asked for by "
                    f"{_requester(user)} · {seconds:.1f}s (including safety checks)"
                ),
                file=attachment,
                allowed_mentions=discord.AllowedMentions.none(),
            )
    except discord.HTTPException as exc:
        logger.warning("image delivery failed: %s", type(exc).__name__)
        return None
    finally:
        attachment.close()
        stream.close()
    return posted


async def deliver_requested(
    message: discord.Message,
    reply: discord.Message | None,
    profile: ai_gateway.ImageProfile,
    prompt: str,
) -> None:
    """Make the picture a member asked the AI for, or say honestly why not.

    Who asks, where and the id that counts come from the member's own message,
    never from the model.
    """

    async def explain(text: str, *, uncertain: bool = False) -> None:
        # The AI remembers its "I'm making your picture"; without this it would
        # later tell the member that it made one.
        ai_conversation_service.append(
            message.guild.id,
            message.channel.id,
            user_id=message.author.id,
            role="assistant",
            text=(
                f"Picture delivery unconfirmed. {text}"
                if uncertain
                else f"No picture was posted in this attempt. {text}"
            ),
            picture_request=message.id,
        )
        with contextlib.suppress(discord.HTTPException):
            if reply is not None:
                await reply.edit(content=text)
            else:
                await message.channel.send(
                    text, allowed_mentions=discord.AllowedMentions.none()
                )

    guild, member, channel = message.guild, message.author, message.channel
    if guild is None or not isinstance(member, discord.Member):
        return
    try:
        problem = _posting_problem(
            channel, channel.permissions_for(member), channel.permissions_for(guild.me)
        )
        if problem is not None:
            usage.record(
                "budget",
                "image.permission",
                "denied",
                scope=usage.discord_scope(getattr(message, "id", None), guild.id),
                unique=True,
            )
            await explain(problem)
            return
        async with channel.typing():
            result = await ai_gateway.execute_image(
                ai_gateway.ImageRequest(
                    request_id=message.id,
                    guild_id=guild.id,
                    user_id=member.id,
                    profile=profile,
                    prompt=prompt,
                    level=await asked_picture_level(guild.id, place_id(channel)),
                    channel_id=place_id(channel),
                ),
            )
        if result.image is None or result.status != "success":
            await explain(denial(result))
        else:
            with usage.bind(usage.discord_scope(message.id, guild.id)):
                posted = await _publish(channel, member, profile, result)
                if posted is None:
                    await explain(_UNDELIVERED)
                else:
                    # Only Discord's acknowledgement proves delivery. Never copy
                    # the tool description, attachment or signed URL into history.
                    ai_conversation_service.append(
                        guild.id,
                        channel.id,
                        user_id=member.id,
                        role="assistant",
                        text="I generated and posted the picture. Reply to the posted image to inspect it.",
                        message_ids=(posted.id,) if isinstance(posted.id, int) else (),
                        picture_request=message.id,
                    )
    except Exception as exc:
        # The member was told that a picture comes: never leave that standing.
        logger.warning("requested image failed: %s", type(exc).__name__)
        await explain(_STATUS_MESSAGES["unavailable"], uncertain=True)


async def on_picture_requested(
    *,
    message: discord.Message,
    reply: discord.Message | None,
    profile: str,
    prompt: str,
) -> None:
    """``ai.picture_requested``: a picture outlasts the event bus, so run it apart."""
    tasks.spawn(
        "ai:picture",
        deliver_requested(message, reply, ai_gateway.ImageProfile(profile), prompt),
    )


class ImagePromptModal(discord.ui.Modal):
    prompt: discord.ui.TextInput = discord.ui.TextInput(
        label="Describe your image (posted publicly)",
        placeholder="Posted here with your name. Sent to Cloudflare, and to OpenAI for safety checks.",
        style=discord.TextStyle.paragraph,
        min_length=1,
        max_length=2048,
    )

    def __init__(self, profile: ai_gateway.ImageProfile) -> None:
        super().__init__(title=f"Imagine — {profile.value.title()}", timeout=180)
        self.profile = profile

    async def on_submit(self, interaction: discord.Interaction) -> None:
        with (
            usage.bind(usage.discord_scope(interaction.id, interaction.guild_id)),
            usage.observe("interaction", "image.modal", unique=True),
        ):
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
    problem = _posting_problem(
        interaction.channel, interaction.permissions, interaction.app_permissions
    )
    if problem is not None:
        await interaction.response.send_message(problem, ephemeral=True)
        return
    await interaction.response.send_modal(ImagePromptModal(profile))
