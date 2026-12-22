"""A member's own BTD6 stats: private key form and the pages it opens.

The key is read from the form, handed to
:func:`services.btd6_profile_service.load_profile` and dropped. Everything here
answers ephemerally, so only the member sees their stats.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from urllib.parse import urlparse

import discord

from core.runtime.interaction_helpers import safe_defer, safe_followup
from services import btd6_profile_service as profiles
from utils.btd6 import player_stats
from views.base import BaseView

logger = logging.getLogger("bot.views.btd6.profile")

_COLOR = discord.Color.green()
_ART_HOST = "static-api.nkstatic.com"
_PageBuilder = Callable[
    [player_stats.Doc, player_stats.Doc],
    list[player_stats.Section],
]

# id -> (emoji, label, builder)
PAGES: dict[str, tuple[str, str, _PageBuilder]] = {
    "overview": ("👤", "Overview", player_stats.overview),
    "monkeys": ("🗼", "Monkeys", player_stats.monkeys),
    "maps": ("🗺️", "Maps", player_stats.maps),
    "events": ("🏆", "Events", player_stats.events),
    "collection": ("🎒", "Collection", player_stats.collection),
}


def _art_url(value: object) -> str | None:
    """Only Ninja Kiwi's own picture host; anything else is ignored."""
    if not isinstance(value, str):
        return None
    parsed = urlparse(value)
    return value if (parsed.scheme, parsed.netloc) == ("https", _ART_HOST) else None


def build_profile_embed(
    profile: profiles.PlayerProfile,
    page: str = "overview",
) -> discord.Embed:
    emoji, label, builder = PAGES[page]
    raw_name = str(profile.public.get("displayName") or "Your BTD6 stats")
    name = discord.utils.escape_markdown(raw_name[:60])
    embed = discord.Embed(
        title=f"{emoji} {name} · {label}",
        description=player_stats.rank_text(profile.save, profile.public),
        color=_COLOR,
    )
    if avatar := _art_url(profile.public.get("avatarURL")):
        embed.set_thumbnail(url=avatar)
    for heading, lines in builder(profile.save, profile.public):
        embed.add_field(name=heading, value="\n".join(lines)[:1024], inline=True)
    if not embed.fields:
        embed.add_field(name="Nothing to show", value="No stats here yet.")
    footer = "Only you can see this. Your key was not saved."
    if not profile.save or not profile.public:
        footer += " Ninja Kiwi sent only part of your stats; try again later."
    embed.set_footer(text=footer)
    return embed


class PlayerStatsView(BaseView):
    """One button per page; the member's numbers live only in this view."""

    def __init__(
        self,
        author: discord.Member | discord.User,
        profile: profiles.PlayerProfile,
    ) -> None:
        super().__init__(author, timeout=600)
        self._profile = profile
        self._buttons: dict[str, discord.ui.Button] = {}
        for page, (emoji, label, _builder) in PAGES.items():
            button: discord.ui.Button = discord.ui.Button(label=label, emoji=emoji)
            button.callback = self._opener(page)  # type: ignore[method-assign]
            self._buttons[page] = button
            self.add_item(button)
        self._mark("overview")

    def _mark(self, current: str) -> None:
        for page, button in self._buttons.items():
            button.disabled = page == current
            button.style = (
                discord.ButtonStyle.primary
                if page == current
                else discord.ButtonStyle.secondary
            )

    def _opener(self, page: str):  # noqa: ANN202 - a discord.py item callback
        async def _open(interaction: discord.Interaction) -> None:
            self._mark(page)
            await interaction.response.edit_message(
                embed=build_profile_embed(self._profile, page),
                view=self,
            )

        return _open


_NOT_A_KEY = (
    "❌ That key doesn't work. It should start with `oak_`. Check that you copied "
    "all of it, or generate a new one in the game: **Settings → Account → Open "
    "Data API**."
)
_UNAVAILABLE = (
    "⏳ Ninja Kiwi isn't answering right now. Your key may be fine; please try "
    "again in a few minutes."
)


class PlayerKeyModal(discord.ui.Modal, title="Your BTD6 stats"):
    """Private form for the Open Access Key."""

    key: discord.ui.TextInput = discord.ui.TextInput(
        label="Open Access Key",
        placeholder="oak_…",
        required=True,
        max_length=80,
    )

    async def on_submit(self, interaction: discord.Interaction) -> None:
        if not await safe_defer(interaction, ephemeral=True, thinking=True):
            return
        try:
            profile = await profiles.load_profile(
                interaction.user.id,
                str(self.key.value),
            )
        except profiles.InvalidKeyError:
            await safe_followup(interaction, _NOT_A_KEY, ephemeral=True)
            return
        except profiles.LookupCooldownError as exc:
            await safe_followup(
                interaction,
                f"⏳ Please wait {exc.seconds} seconds before you look again.",
                ephemeral=True,
            )
            return
        except profiles.ProfileUnavailableError:
            await safe_followup(interaction, _UNAVAILABLE, ephemeral=True)
            return
        view = PlayerStatsView(interaction.user, profile)
        view.message = await safe_followup(
            interaction,
            embed=build_profile_embed(profile),
            view=view,
            ephemeral=True,
        )


__all__ = [
    "PAGES",
    "PlayerKeyModal",
    "PlayerStatsView",
    "build_profile_embed",
]
