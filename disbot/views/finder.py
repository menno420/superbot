"""The "Find something" box and its answers, shared by Help and Settings.

``!help <words>``, ``/help <words>``, the 🔎 button on Help and the 🔎 button on
Settings all end here, so the same words give the same answer everywhere. The
search itself is :mod:`services.task_finder`; opening a result is
:mod:`views.settings.destinations`, which reads permission at the click.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import TYPE_CHECKING
from uuid import uuid4

import discord

from core.runtime.interaction_helpers import safe_defer, safe_edit, safe_followup
from services.task_finder import MAX_RESULTS, Entry, find
from utils.ui_constants import INFO_COLOR
from views.base import BaseView, member_is_admin
from views.navigation import attach_back_button, help_nav_attachments
from views.private_panel import (
    defer_private_panel,
    private_menu_destination,
    private_response,
    privileged,
)
from views.settings.destinations import (
    DestinationError,
    needs_admin,
    open_destination,
    open_task_action,
    task_available,
)

if TYPE_CHECKING:
    from services.help_projection import HelpProjection

FIND_LABEL = "Find something"


async def find_for(
    source: object,
    query: str,
    projection: HelpProjection | None = None,
) -> list[Entry]:
    """What ``query`` finds for the person behind an interaction or a context.

    ``projection`` is what they may see, when the caller has just resolved it.
    """
    from services.governance_service import GovernanceContext
    from services.help_projection import project_help

    if isinstance(source, discord.Interaction):
        member: object = source.user
        gctx = GovernanceContext.from_interaction(source)
    else:
        member = source.author  # type: ignore[attr-defined]
        gctx = GovernanceContext.from_ctx(source)  # type: ignore[arg-type]
    if projection is None:
        projection = await project_help(gctx)
    admin = member_is_admin(member)

    # Rank first. Only resolve matching actions, once per gate per request.
    gates: dict[tuple[str, str], bool] = {}

    def allowed(entry: Entry) -> bool:
        if entry.panel_permission:
            gate = gates.setdefault((entry.subsystem, entry.panel_permission), False)
            return gate and task_available(entry, getattr(member, "id", None))
        if needs_admin(entry.destination):
            return admin
        return projection.is_subsystem_advertised(entry.subsystem)

    results = find(query, allowed=allowed)
    if gates:
        from services.help_projection import advertises_action

        for key in gates:
            gates[key] = await advertises_action(source, *key)
        if any(gates.values()):
            results = find(query, allowed=allowed)
    return results


def build_results_embed(query: str, results: list[Entry]) -> discord.Embed:
    """The answer, in the person's own words, or a plain "nothing found"."""
    asked = discord.utils.escape_markdown(" ".join(query.split())[:80])
    if not results:
        if " ".join(query.casefold().split()) in {
            "suggestions",
            "set up suggestions",
            "suggesties",
            "suggesties instellen",
        }:
            return discord.Embed(
                title="Community suggestions",
                description="There is no structured suggestion inbox here. Use a discussion channel for ideas or a poll to vote.",
                color=INFO_COLOR,
            )
        return discord.Embed(
            title="🔎 Nothing found",
            description=(
                f"No matching option is available to you here for “{asked}”. "
                "Try **Search again** with fewer words or open `/help` to browse."
            ),
            color=INFO_COLOR,
        )
    embed = discord.Embed(title=f"🔎 “{asked}”", color=INFO_COLOR)
    embed.description = "\n".join(
        f"{entry.emoji or '•'} **{entry.title}**"
        + (f"\n-# {entry.detail[:120]}" if entry.detail else "")
        for entry in results
    )
    return embed


def private_result(entry: Entry, *, personal: bool = False) -> bool:
    """Apply the same privacy boundary to an offered list and its buttons."""
    # An unsolicited AI suggestion is not an explicit public game command.
    requires_private = privileged if personal else private_menu_destination
    kind, _, target = entry.destination.partition(":")
    return (
        needs_admin(entry.destination)
        or kind == "member"
        or (kind == "panel" and requires_private(target))
    )


def search_builder(
    query: str, actor_id: int, *, limit: int = MAX_RESULTS
) -> Callable[[discord.Interaction], Awaitable[tuple[discord.Embed, discord.ui.View]]]:
    """Resolve results for the current actor, including on a later private click."""

    async def current(
        interaction: discord.Interaction,
    ) -> tuple[discord.Embed, discord.ui.View]:
        # A destination can itself be a shared view. Its Back button still
        # belongs to the requester, including when another admin presses it.
        if interaction.user.id != actor_id:
            return discord.Embed(
                title="Start your own search",
                description="Use **Search again** or open `/help` → **Find something**.",
                color=INFO_COLOR,
            ), FindResultsView(interaction.user, "", [])
        results = (await find_for(interaction, query))[:limit]
        return build_results_embed(query, results), FindResultsView(
            interaction.user, query, results
        )

    return current


class _ResultButton(discord.ui.Button):  # type: ignore[type-arg]
    def __init__(self, entry: Entry, *, first: bool, row: int) -> None:
        super().__init__(
            label=entry.title[:80],
            style=(
                discord.ButtonStyle.primary if first else discord.ButtonStyle.secondary
            ),
            row=row,
        )
        self.entry = entry

    async def callback(self, interaction: discord.Interaction) -> None:
        view: FindResultsView = self.view  # type: ignore[assignment]
        if not await safe_defer(interaction):
            return
        try:
            if self.entry.panel_permission:
                embed, panel = await open_task_action(
                    interaction, self.entry, results=view
                )
            else:
                embed, panel = await open_destination(
                    interaction, self.entry.destination
                )
        except DestinationError as exc:
            await safe_followup(interaction, str(exc), ephemeral=True)
            return

        if self.entry.action == "role_menu":
            # The list owns Back to results, including after a redraw.
            if view.channel_role_menu:
                await safe_edit(
                    interaction,
                    embed=embed,
                    view=panel,
                    attachments=[],
                    replace_panel=True,
                )
            else:
                await private_response(interaction, embed, panel)
            return

        attach_back_button(
            panel,
            label="◀ Back to results",
            custom_id="finder:back",
            parent_builder=search_builder(view.query, interaction.user.id),
            private=True,
        )
        if private_result(self.entry):
            await private_response(interaction, embed, panel)
            return
        await safe_edit(
            interaction,
            embed=embed,
            view=panel,
            attachments=help_nav_attachments(panel),
        )


class FindResultsView(BaseView):
    """One button per answer, the best first, and a way to search again."""

    def __init__(
        self,
        author: discord.Member | discord.User,
        query: str,
        results: list[Entry],
        *,
        prefix_search: bool = False,
    ) -> None:
        super().__init__(author)
        self.query = query
        self.results = results
        self.channel_role_menu = (
            prefix_search
            and len(results) == 1
            and results[0].action == "role_menu"
            and results[0].destination == "panel:role"
            and results[0].panel_permission == "manage_roles"
        )
        for position, entry in enumerate(results):
            self.add_item(
                _ResultButton(entry, first=position == 0, row=position // 2),
            )
        self.add_item(FindButton(custom_id="finder:again", row=3, label="Search again"))

    def build_embed(self) -> discord.Embed:
        if not self.channel_role_menu:
            return build_results_embed(self.query, self.results)
        # Do not echo a query on the public prefix route.
        return discord.Embed(
            title="Let members pick their own roles",
            description=(
                "Open role menus here to preview buttons or a dropdown. "
                "Everyone here can see the menus and drafts. Only you can edit them."
            ),
        )


class FindModal(discord.ui.Modal, title="Find something"):  # type: ignore[call-arg]
    """One plain question; the answer is private."""

    wanted: discord.ui.TextInput = discord.ui.TextInput(
        label="What do you want to do?",
        placeholder="block a word, see my level, open a ticket…",
        max_length=100,
    )

    def __init__(self) -> None:
        super().__init__(custom_id=f"finder:search:{uuid4().hex}", timeout=300)

    async def on_submit(self, interaction: discord.Interaction) -> None:
        if not await defer_private_panel(interaction):
            return
        query = self.wanted.value
        results = await find_for(interaction, query)
        await private_response(
            interaction,
            build_results_embed(query, results),
            FindResultsView(interaction.user, query, results),
        )


class FindButton(discord.ui.Button):  # type: ignore[type-arg]
    """🔎 on Help and on Settings. Its answer is for the person who pressed it."""

    def __init__(
        self,
        *,
        custom_id: str,
        row: int,
        label: str = FIND_LABEL,
    ) -> None:
        super().__init__(
            label=label,
            emoji="🔎",
            style=discord.ButtonStyle.primary,
            custom_id=custom_id,
            row=row,
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        await interaction.response.send_modal(FindModal())


__all__ = [
    "FIND_LABEL",
    "FindButton",
    "FindModal",
    "FindResultsView",
    "build_results_embed",
    "find_for",
    "private_result",
    "search_builder",
]
