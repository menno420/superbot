"""A member's own BTD6 stats: private key form and the pages it opens.

The key comes from the form, or from the database when the member asked the bot
to remember it. Everything here answers ephemerally, so only the member sees
their stats.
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
    *,
    remembered: bool = False,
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
    footer = "Only you can see this. Your key is " + (
        "saved." if remembered else "not saved."
    )
    if not profile.save or not profile.public:
        footer += " Ninja Kiwi sent only part of your stats; try again later."
    embed.set_footer(text=footer)
    return embed


class PlayerStatsView(BaseView):
    """One button per page, plus remember/forget for the key.

    The member's numbers and key live only in this view, until it times out.
    """

    def __init__(
        self,
        author: discord.Member | discord.User,
        profile: profiles.PlayerProfile,
        key: str,
        *,
        remembered: bool = False,
    ) -> None:
        super().__init__(author, timeout=600)
        self._profile = profile
        self._key: str | None = key
        self._remembered = remembered
        self._page = "overview"
        self._buttons: dict[str, discord.ui.Button] = {}
        for page, (emoji, label, _builder) in PAGES.items():
            button: discord.ui.Button = discord.ui.Button(
                label=label,
                emoji=emoji,
                row=0,
            )
            button.callback = self._opener(page)  # type: ignore[method-assign]
            self._buttons[page] = button
            self.add_item(button)
        self._key_button: discord.ui.Button = discord.ui.Button(row=1)
        self._key_button.callback = self._toggle_key  # type: ignore[method-assign]
        self.add_item(self._key_button)
        self._rerender()

    def embed(self) -> discord.Embed:
        return build_profile_embed(
            self._profile,
            self._page,
            remembered=self._remembered,
        )

    def _rerender(self) -> None:
        for page, button in self._buttons.items():
            current = page == self._page
            button.disabled = current
            button.style = (
                discord.ButtonStyle.primary
                if current
                else discord.ButtonStyle.secondary
            )
        self._key_button.label = (
            "Forget my key" if self._remembered else "Remember my key"
        )
        self._key_button.emoji = "🗑️" if self._remembered else "💾"

    def _opener(self, page: str):  # noqa: ANN202 - a discord.py item callback
        async def _open(interaction: discord.Interaction) -> None:
            self._page = page
            self._rerender()
            await interaction.response.edit_message(embed=self.embed(), view=self)

        return _open

    async def _toggle_key(self, interaction: discord.Interaction) -> None:
        if not await safe_defer(interaction):
            return
        if self._remembered:
            if not await _forget(interaction):
                return
            self._remembered = False
            self._key = None
            self.remove_item(self._key_button)
        elif self._key is not None:
            try:
                await profiles.remember_key(interaction.user.id, self._key)
            except profiles.ProfileError:
                await safe_followup(
                    interaction,
                    "❌ I couldn't save your key. Please try again later.",
                    ephemeral=True,
                )
                return
            self._remembered = True
            await safe_followup(interaction, _REMEMBERED, ephemeral=True)
        self._rerender()
        await interaction.edit_original_response(embed=self.embed(), view=self)

    async def on_timeout(self) -> None:
        self._key = None
        await super().on_timeout()


_REMEMBERED = (
    "💾 Key saved. **My Stats** now opens your stats right away, in every server "
    "where you use this bot. Press **Forget my key** there to delete it."
)
_FORGOTTEN = (
    "🗑️ Your key is deleted from the bot. Older backups may still contain it for "
    "a while."
)
_NOT_A_KEY = (
    "❌ That key doesn't work. It should start with `oak_`. Check that you copied "
    "all of it, or generate a new one in the game: **Settings → Account → Open "
    "Data API**."
)
_REMEMBERED_KEY_FAILS = (
    "❌ Your saved key no longer works. Generate a new one in the game: "
    "**Settings → Account → Open Data API**. Then enter it here."
)
_UNAVAILABLE = (
    "⏳ Ninja Kiwi isn't answering right now. Your key may be fine; please try "
    "again in a few minutes."
)


async def _forget(interaction: discord.Interaction) -> bool:
    """Delete the remembered key and say so. ``False`` when that failed."""
    try:
        await profiles.forget_key(interaction.user.id)
    except profiles.KeyStorageError:
        await safe_followup(
            interaction,
            "❌ I couldn't delete your key. It is still saved; please try again.",
            ephemeral=True,
        )
        return False
    await safe_followup(interaction, _FORGOTTEN, ephemeral=True)
    return True


def _explain(error: profiles.ProfileError) -> str:
    if isinstance(error, profiles.LookupCooldownError):
        return f"⏳ Please wait {error.seconds} seconds before you look again."
    if isinstance(error, profiles.InvalidKeyError):
        return _NOT_A_KEY
    return _UNAVAILABLE


class RememberedKeyView(BaseView):
    """Shown when a remembered key gave no stats: replace it or forget it."""

    @discord.ui.button(label="Enter another key", emoji="🔑")
    async def enter_btn(
        self,
        interaction: discord.Interaction,
        _: discord.ui.Button,
    ) -> None:
        # Modal exception: send_modal must be the initial response.
        await interaction.response.send_modal(PlayerKeyModal())

    @discord.ui.button(label="Forget my key", emoji="🗑️")
    async def forget_btn(
        self,
        interaction: discord.Interaction,
        _: discord.ui.Button,
    ) -> None:
        if await safe_defer(interaction, ephemeral=True):
            await _forget(interaction)


async def _send_stats(
    interaction: discord.Interaction,
    profile: profiles.PlayerProfile,
    key: str,
    *,
    remembered: bool,
) -> None:
    view = PlayerStatsView(interaction.user, profile, key, remembered=remembered)
    view.message = await safe_followup(
        interaction,
        embed=view.embed(),
        view=view,
        ephemeral=True,
    )


async def _saved_key(user_id: int) -> str | None:
    try:
        return await profiles.remembered_key(user_id)
    except profiles.KeyStorageError:
        return None  # the form still works without the database


async def _show(interaction: discord.Interaction, key: str) -> None:
    """Show the stats behind a remembered key, or what went wrong."""
    try:
        profile = await profiles.load_profile(interaction.user.id, key)
    except profiles.ProfileError as exc:
        text = (
            _REMEMBERED_KEY_FAILS
            if isinstance(exc, profiles.InvalidKeyError)
            else _explain(exc)
        )
        view = RememberedKeyView(interaction.user)
        view.message = await safe_followup(
            interaction,
            text,
            view=view,
            ephemeral=True,
        )
        return
    await _send_stats(interaction, profile, key, remembered=True)


async def show_remembered_stats(interaction: discord.Interaction) -> bool:
    """Answer a deferred interaction from a remembered key; ``False`` if none."""
    key = await _saved_key(interaction.user.id)
    if key is None:
        return False
    await _show(interaction, key)
    return True


async def open_profile(interaction: discord.Interaction) -> None:
    """The stats of a remembered key, else the private form.

    The one quick read comes before the response, because a form can only be the
    first answer to a click.
    """
    key = await _saved_key(interaction.user.id)
    if key is None:
        await interaction.response.send_modal(PlayerKeyModal())
        return
    if await safe_defer(interaction, ephemeral=True, thinking=True):
        await _show(interaction, key)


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
        key = str(self.key.value).strip()
        try:
            profile = await profiles.load_profile(interaction.user.id, key)
        except profiles.ProfileError as exc:
            await safe_followup(interaction, _explain(exc), ephemeral=True)
            return
        remembered = await _saved_key(interaction.user.id) == key
        await _send_stats(interaction, profile, key, remembered=remembered)


__all__ = [
    "PAGES",
    "PlayerKeyModal",
    "PlayerStatsView",
    "RememberedKeyView",
    "build_profile_embed",
    "open_profile",
    "show_remembered_stats",
]
