"""Making a portrait for your own card: describe, look alone, then use it."""

from __future__ import annotations

import io

import discord

from core.runtime.interaction_helpers import safe_defer, safe_edit, safe_followup
from services import portrait_service as portraits
from utils.ui_constants import INFO_COLOR, SUCCESS_COLOR
from views.ai.image_generation import denial
from views.base import BaseView

FILE_NAME = "portrait.jpg"
_OFF = "Portraits are not on in this server."
_WAITS = "Your last portrait was reported. You can make another when staff have looked."


def _file(image: bytes) -> discord.File:
    return discord.File(io.BytesIO(image), FILE_NAME)


def _embed(
    title: str, text: str, *, picture: bool, done: bool = False
) -> discord.Embed:
    embed = discord.Embed(
        title=title, description=text, color=SUCCESS_COLOR if done else INFO_COLOR
    )
    if picture:
        embed.set_image(url=f"attachment://{FILE_NAME}")
    return embed


class DescribeModal(discord.ui.Modal, title="A portrait for your card"):  # type: ignore[call-arg]
    description: discord.ui.TextInput = discord.ui.TextInput(
        label="Who is your character?",
        placeholder="A cheerful fox with a green cape and round glasses",
        style=discord.TextStyle.paragraph,
        min_length=5,
        max_length=portraits.MAX_DESCRIPTION,
    )

    async def on_submit(self, interaction: discord.Interaction) -> None:
        if await safe_defer(interaction, ephemeral=True, thinking=True):
            await make(interaction, str(self.description.value))


async def make(interaction: discord.Interaction, description: str) -> None:
    """Have it made and show it to the member alone."""
    guild_id, user_id = interaction.guild_id or 0, interaction.user.id
    if not await portraits.is_on(guild_id):
        await safe_followup(interaction, _OFF, ephemeral=True)
        return
    now = await portraits.of(guild_id, user_id)
    if now is not None and now.reported:  # before a picture is spent on it
        await safe_followup(interaction, _WAITS, ephemeral=True)
        return
    made = await portraits.make(
        request_id=interaction.id,
        guild_id=guild_id,
        user_id=user_id,
        description=description,
    )
    if not isinstance(made, bytes):
        await safe_followup(interaction, denial(made), ephemeral=True)
        return
    view = MadeView(interaction.user, description, made)
    view.message = await safe_followup(
        interaction,
        embed=_embed(
            "🎨 Your portrait",
            "Only you see it. Nothing is saved yet.\n"
            "-# Try again makes a new one, and counts as another of your pictures.",
            picture=True,
        ),
        view=view,
        file=_file(made),
        ephemeral=True,
    )


class MadeView(BaseView):
    STANDARD_NAV = False

    def __init__(
        self, author: discord.Member | discord.User, description: str, image: bytes
    ) -> None:
        super().__init__(author, public=False, timeout=600)
        self.description = description
        self.image = image

    @discord.ui.button(label="Use this", emoji="✅", style=discord.ButtonStyle.success)
    async def use(self, interaction: discord.Interaction, _: discord.ui.Button) -> None:
        if not await safe_defer(interaction):
            return
        if not await portraits.keep(
            interaction.guild_id or 0, interaction.user.id, self.image
        ):
            await safe_followup(
                interaction,
                "This could not be saved. Portraits may be off now, or your last one "
                "waits for staff.",
                ephemeral=True,
            )
            return
        await safe_edit(
            interaction,
            embed=_embed(
                "✅ This is on your card now",
                "Members see it with `!profile`. Your Discord picture stays as it is; "
                "you can save this one from here and use it there yourself.",
                picture=True,
                done=True,
            ),
            view=discord.ui.View(),
        )
        self.stop()

    @discord.ui.button(label="Try again", emoji="🔄")
    async def again(
        self, interaction: discord.Interaction, _: discord.ui.Button
    ) -> None:
        if await safe_defer(interaction, ephemeral=True, thinking=True):
            await make(interaction, self.description)

    @discord.ui.button(label="Cancel")
    async def cancel(
        self, interaction: discord.Interaction, _: discord.ui.Button
    ) -> None:
        if not await safe_defer(interaction):
            return
        await safe_edit(
            interaction,
            embed=_embed("Nothing was saved", "Your card is the same.", picture=False),
            view=discord.ui.View(),
            attachments=[],
        )
        self.stop()


class PortraitView(BaseView):
    """What you have now, and what making one means, before anything is sent."""

    STANDARD_NAV = False

    def __init__(
        self,
        author: discord.Member | discord.User,
        now: portraits.Portrait | None,
        *,
        can_make: bool = True,
    ) -> None:
        super().__init__(author, public=False, timeout=600)
        if now is None:
            self.remove_item(self.delete)
        if not can_make or (now is not None and now.reported):
            self.remove_item(self.new)

    @discord.ui.button(label="Make one", emoji="🎨", style=discord.ButtonStyle.primary)
    async def new(self, interaction: discord.Interaction, _: discord.ui.Button) -> None:
        await interaction.response.send_modal(DescribeModal())

    @discord.ui.button(label="Remove mine", emoji="🗑️")
    async def delete(
        self, interaction: discord.Interaction, _: discord.ui.Button
    ) -> None:
        if not await safe_defer(interaction):
            return
        await portraits.remove(interaction.guild_id or 0, interaction.user.id)
        await safe_edit(
            interaction,
            embed=_embed(
                "Your portrait is gone",
                "Your card shows your Discord picture again.",
                picture=False,
            ),
            view=PortraitView(interaction.user, None),
            attachments=[],
        )
        self.stop()


async def open_portrait(interaction: discord.Interaction) -> None:
    if not await safe_defer(interaction, ephemeral=True, thinking=True):
        return
    guild_id = interaction.guild_id or 0
    if not await portraits.is_on(guild_id):
        await safe_followup(interaction, _OFF, ephemeral=True)
        return
    now = await portraits.of(guild_id, interaction.user.id)
    text = (
        "Describe a character you made up and the AI draws it for your SuperBot card. "
        "You see it first, alone.\n\n"
        "**Not possible:** real people, also not yourself or a friend; characters from "
        "films, games or books; children.\n"
        "**Your words** go to Cloudflare, which draws, and OpenAI, which checks. "
        "SuperBot keeps the picture, not the words.\n"
        "**Others** can report a portrait. Staff can remove it.\n"
        "-# This is a trial. It never changes your Discord picture."
    )
    if now is not None and now.reported:
        text = f"⚠️ {_WAITS}\n\n{text}"
    level = await portraits.level_of(guild_id, interaction.user.id)
    ai_on = await portraits.ai_is_on(guild_id)
    if not ai_on:
        text = (
            "⛔ The AI is off in this server, so no portrait can be made now. An admin "
            f"can turn it on with `!ai`.\n\n{text}"
        )
    if level < portraits.MIN_LEVEL:
        text = (
            f"🔒 **From level {portraits.MIN_LEVEL}.** You are level {level} here. "
            f"Chatting gives you levels.\n\n{text}"
        )
    can_make = ai_on and level >= portraits.MIN_LEVEL
    view = PortraitView(interaction.user, now, can_make=can_make)
    more = {"file": _file(now.image)} if now is not None else {}
    view.message = await safe_followup(
        interaction,
        embed=_embed("🎨 A portrait for your card", text, picture=now is not None),
        view=view,
        ephemeral=True,
        **more,
    )


class StaffPortraitView(BaseView):
    """Under the staff view of somebody with a portrait."""

    STANDARD_NAV = False

    def __init__(
        self,
        author: discord.Member | discord.User,
        member: discord.Member,
        *,
        reported: bool,
    ) -> None:
        super().__init__(author, public=False, timeout=600)
        self.member = member
        if not reported:
            self.remove_item(self.fine)

    async def _allowed(self, interaction: discord.Interaction) -> bool:
        from services.member_card_service import may_see_more

        if not await safe_defer(interaction):
            return False
        if await may_see_more(interaction.user, interaction.guild):
            return True
        await safe_followup(interaction, "This is only for staff.", ephemeral=True)
        return False

    async def _done(self, interaction: discord.Interaction, words: str) -> None:
        await safe_edit(
            interaction,
            embed=_embed(
                words,
                f"{self.member.mention}\n-# Cards posted earlier are pictures and do not "
                "change. Delete such a message if it has to go.",
                picture=False,
                done=True,
            ),
            view=discord.ui.View(),
            attachments=[],
        )
        self.stop()

    @discord.ui.button(label="Remove portrait", style=discord.ButtonStyle.danger)
    async def delete(
        self, interaction: discord.Interaction, _: discord.ui.Button
    ) -> None:
        if not await self._allowed(interaction):
            return
        await portraits.remove(self.member.guild.id, self.member.id)
        await _log(self.member, interaction.user.id, "Portrait removed")
        await self._done(interaction, "The portrait is removed")

    @discord.ui.button(label="It is fine, show it again")
    async def fine(
        self, interaction: discord.Interaction, _: discord.ui.Button
    ) -> None:
        if not await self._allowed(interaction):
            return
        await portraits.approve(self.member.guild.id, self.member.id)
        await _log(self.member, interaction.user.id, "Portrait approved")
        await self._done(interaction, "The portrait is shown again")


async def _log(member: discord.Member, actor: int, action: str) -> bool:
    from services import server_logging

    return await server_logging.log_event(
        member.guild,
        action=action,
        target_id=member.id,
        actor_id=actor,
        reason="AI portrait on a member card",
    )


async def report(interaction: discord.Interaction, member: discord.Member) -> None:
    """Hide it at once and tell staff; the reporter is only named to staff."""
    from views.members.card import build_card

    # The card itself is answered, so it can be drawn again without the portrait.
    if not await safe_defer(interaction):
        return
    told = True
    if await portraits.report(member.guild.id, member.id, interaction.user.id):
        told = await _log(member, interaction.user.id, "Portrait reported")
    embed, file, view = await build_card(member, interaction.user, interaction.channel)
    await safe_edit(
        interaction,
        embed=embed,
        view=view or discord.ui.View(),
        attachments=[file] if file is not None else [],
    )
    await safe_followup(
        interaction,
        "Thank you. The portrait is hidden until staff have looked at it."
        + ("" if told else " This server has no log for it, so tell a moderator too."),
        ephemeral=True,
    )


__all__ = [
    "DescribeModal",
    "MadeView",
    "PortraitView",
    "StaffPortraitView",
    "open_portrait",
    "report",
]
