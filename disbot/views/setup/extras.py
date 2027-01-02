"""Optional features the wizard steps do not cover, each one pick away."""

from __future__ import annotations

from dataclasses import dataclass

import discord

from core.runtime.interaction_helpers import safe_defer, safe_edit, safe_followup
from views.base import BaseView


@dataclass(frozen=True)
class _Extra:
    """One optional feature shown in the extras menu."""

    emoji: str
    label: str
    blurb: str  # one plain line of what it does
    command: str  # the command that opens it later
    destination: str  # where picking it goes (views.settings.destinations)


_EXTRAS: tuple[_Extra, ...] = (
    _Extra(
        "🏆",
        "Hall of Fame",
        "pin the messages your members love the most",
        "!starboard",
        "config:starboard",
    ),
    _Extra(
        "🔢",
        "Live member counts",
        "show member and online counts right in your channel list",
        "!counters",
        "settings:counters",
    ),
    _Extra(
        "🛡️",
        "Raid & new-account protection",
        "slow down raids and hold brand-new accounts for a look",
        "!security",
        "settings:security",
    ),
    _Extra(
        "🖼️",
        "Image filtering",
        "catch unwanted images automatically",
        "!imagemod",
        "settings:image_moderation",
    ),
    _Extra(
        "🙏",
        "Thank-you points",
        "let members thank each other and build up reputation",
        "!karma",
        "settings:karma",
    ),
    _Extra(
        "🤖",
        "AI helper",
        "let members ask the bot questions in plain language",
        "!aimenu",
        "panel:ai",
    ),
    _Extra(
        "🎭",
        "Pick-your-own roles",
        "let members choose their own roles from a menu",
        "!roles",
        "panel:role",
    ),
    _Extra(
        "🎉",
        "Giveaways",
        "run a prize draw members enter with one click",
        "/giveaway start",
        "settings:proof_channel",
    ),
    _Extra(
        "🏴‍☠️",
        "Speech styles",
        "make a member talk like a pirate for a while, just for fun",
        "/speechlock",
        "settings:uwulock",
    ),
)


def build_extras_embed() -> discord.Embed:
    """Render the one-screen extras menu (kept here so its copy stays plain)."""
    embed = discord.Embed(
        title="✨ More you can set up",
        description=(
            "These are all optional — turn on any that fit your server. "
            "Pick one below to open it here."
        ),
        color=discord.Color.blurple(),
    )
    for extra in _EXTRAS:
        embed.add_field(
            name=f"{extra.emoji} {extra.label}",
            value=f"{extra.blurb}\n-# Later: `{extra.command}`",
            inline=False,
        )
    return embed


class _ExtraSelect(discord.ui.Select):  # type: ignore[type-arg]
    """Pick an extra and land on its own panel, in the same message."""

    def __init__(self) -> None:
        super().__init__(
            placeholder="Pick one to set up…",
            options=[
                discord.SelectOption(
                    label=extra.label,
                    value=extra.destination,
                    emoji=extra.emoji,
                    description=extra.blurb[:100],
                )
                for extra in _EXTRAS
            ],
            row=0,
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        from views.navigation import attach_back_button, help_nav_attachments
        from views.settings.destinations import DestinationError, open_destination

        author = interaction.user
        if not await safe_defer(interaction):
            return
        try:
            embed, panel = await open_destination(interaction, self.values[0])
        except DestinationError as exc:
            await safe_followup(interaction, str(exc), ephemeral=True)
            return

        async def _back(
            _interaction: discord.Interaction,
        ) -> tuple[discord.Embed, discord.ui.View]:
            return build_extras_embed(), ExtrasMenuView(author)

        attach_back_button(
            panel,
            label="◀ More to set up",
            custom_id="setup:extras_back",
            parent_builder=_back,
        )
        await safe_edit(
            interaction,
            embed=embed,
            view=panel,
            attachments=help_nav_attachments(panel),
        )


class ExtrasMenuView(BaseView):
    """The optional-extras menu, opened privately from the wizard."""

    def __init__(self, author: discord.Member | discord.User) -> None:
        super().__init__(author, public=False, timeout=600)
        self.add_item(_ExtraSelect())
