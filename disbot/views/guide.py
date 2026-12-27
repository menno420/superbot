"""The guides and the cheat sheet, one page at a time and only for the reader."""

from __future__ import annotations

import discord

from core.runtime.interaction_helpers import safe_defer, safe_edit, safe_followup
from services import guides
from utils.ui_constants import INFO_COLOR
from views.base import BaseView
from views.navigation import attach_back_button, carry_back
from views.private_panel import defer_private_panel, private_response

_SWITCH = {
    guides.MEMBER: ("For members", "👋"),
    guides.STAFF: ("For staff", "🛡️"),
    guides.HANDY: ("Handy commands", "⚡"),
}


class _Contents(discord.ui.Select):  # type: ignore[type-arg]
    def __init__(self, pages: list[guides.Page], page: int) -> None:
        super().__init__(
            placeholder="Go to a page…",
            options=[
                discord.SelectOption(
                    label=f"{number + 1}. {entry.title}",
                    value=str(number),
                    emoji=entry.emoji,
                    default=number == page,
                )
                for number, entry in enumerate(pages)
            ],
            row=0,
        )
        self.titles = [entry.title for entry in pages]

    async def callback(self, interaction: discord.Interaction) -> None:
        view: GuideView = self.view  # type: ignore[assignment]
        await view.go(interaction, view.which, title=self.titles[int(self.values[0])])


class _Turn(discord.ui.Button):  # type: ignore[type-arg]
    def __init__(self, label: str, title: str | None) -> None:
        super().__init__(label=label, disabled=title is None, row=1)
        self.title = title

    async def callback(self, interaction: discord.Interaction) -> None:
        view: GuideView = self.view  # type: ignore[assignment]
        await view.go(interaction, view.which, title=self.title or "")


class _Open(discord.ui.Button):  # type: ignore[type-arg]
    def __init__(self, page: guides.Page) -> None:
        super().__init__(
            label=page.open_label, style=discord.ButtonStyle.primary, row=1
        )
        self.destination = page.open_destination

    async def callback(self, interaction: discord.Interaction) -> None:
        from views.settings.destinations import DestinationError, open_destination

        if not await safe_defer(interaction):
            return
        reader = await guides.Reader.of(interaction)
        try:
            if not reader.may_open(self.destination):
                raise DestinationError("That is not available to you here now.")
            embed, panel = await open_destination(interaction, self.destination)
        except DestinationError as exc:
            await safe_followup(interaction, str(exc), ephemeral=True)
            return
        if isinstance(self.view, GuideView):
            which, title = self.view.which, self.view.pages[self.view.page].title

            async def reopen(
                press: discord.Interaction,
            ) -> tuple[discord.Embed, GuideView]:
                return await build_guide(press, which, title=title)

            attach_back_button(
                panel,
                label="Back to guide",
                custom_id="guide:back",
                parent_builder=reopen,
                private=True,
            )
        await private_response(interaction, embed, panel)


class _Switch(discord.ui.Button):  # type: ignore[type-arg]
    def __init__(self, which: str) -> None:
        label, emoji = _SWITCH[which]
        super().__init__(label=label, emoji=emoji, row=2)
        self.which = which

    async def callback(self, interaction: discord.Interaction) -> None:
        view: GuideView = self.view  # type: ignore[assignment]
        await view.go(interaction, self.which)


class GuideView(BaseView):
    def __init__(
        self,
        author: discord.Member | discord.User,
        which: str,
        pages: list[guides.Page],
        page: int,
        others: list[str],
    ) -> None:
        super().__init__(author, public=False, timeout=900)
        self.which = which
        self.pages = pages
        self.page = page
        if len(pages) > 1:
            self.add_item(_Contents(pages, page))
            before = pages[page - 1].title if page else None
            after = pages[page + 1].title if page + 1 < len(pages) else None
            self.add_item(_Turn("◀ Back", before))
            self.add_item(_Turn("Next ▶", after))
        if pages and pages[page].open_label:
            self.add_item(_Open(pages[page]))
        for other in others:
            self.add_item(_Switch(other))

    def embed(self) -> discord.Embed:
        if not self.pages:
            return discord.Embed(
                title=guides.TITLES[self.which],
                description="There is nothing to show you here right now.",
                color=INFO_COLOR,
            )
        shown = self.pages[self.page]
        embed = discord.Embed(
            title=f"{shown.emoji} {shown.title}",
            description=shown.text,
            color=INFO_COLOR,
        )
        embed.set_footer(
            text=f"{guides.TITLES[self.which]} · {self.page + 1} of {len(self.pages)}"
        )
        return embed

    async def go(
        self, interaction: discord.Interaction, which: str, *, title: str = ""
    ) -> None:
        if not await safe_defer(interaction):
            return
        embed, view = await build_guide(interaction, which, title=title)
        carry_back(self, view)
        if await safe_edit(interaction, embed=embed, view=view):
            self.stop()


async def build_guide(
    interaction: discord.Interaction, which: str = guides.MEMBER, *, title: str = ""
) -> tuple[discord.Embed, GuideView]:
    """One page of a guide for the person who asks, with their rights of this moment."""
    reader = await guides.Reader.of(interaction)
    offered = guides.available(reader)
    if which not in offered:
        which = guides.MEMBER
    pages = await guides.pages(which, reader)
    # By title: pages can have gone since the last one was drawn.
    page = next((n for n, entry in enumerate(pages) if entry.title == title), 0)
    others = [name for name in offered if name != which]
    view = GuideView(interaction.user, which, pages, page, others)
    return view.embed(), view


async def open_guide(
    interaction: discord.Interaction, which: str = guides.MEMBER
) -> None:
    """Answer ``/guide`` and the button on Help privately."""
    if interaction.guild is None:
        await safe_followup(
            interaction,
            "Open the guide inside a server: it shows what you can do there.",
            ephemeral=True,
        )
        return
    if not await defer_private_panel(interaction):
        return
    embed, view = await build_guide(interaction, which)
    await private_response(interaction, embed, view)


__all__ = ["GuideView", "build_guide", "open_guide"]
