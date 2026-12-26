"""What the AI gets to see, shown before anything is sent.

The screen shows :class:`services.setup_advisor_payload.Preview`, which is the whole of
what would leave the bot. No channel is named until the person picks it. **Send** builds
the text again from the server as it is then; a difference shows the new version instead
of sending.
"""

from __future__ import annotations

import logging

import discord

from core.runtime.interaction_helpers import safe_defer, safe_edit, safe_followup
from services import guild_snapshot
from services.setup_advisor_payload import (
    MAX_NAMES,
    Approved,
    Preview,
    approve,
    build,
    choices,
)
from services.setup_plan import DeterministicAdvisor, SetupPlanDraft
from views.base import BaseView

logger = logging.getLogger("bot.views.setup.ai_review.preview")

_PER_MENU = 25

NAMES_ONLY = (
    "I looked at the **names** of your channels only. Your description was not used "
    "and nothing was sent to an AI."
)
NO_ANSWER = (
    "The AI gave no suggestion I could use, so these come from the **names** of your "
    "channels."
)
NO_IDEAS = "The AI had no suggestions for this server."
CHANGED = (
    "Your server changed in the meantime. This is the new version; check it again."
)


def build_preview_embed(preview: Preview, note: str = "") -> discord.Embed:
    """Everything that would be sent, and what never is."""
    names = " ".join(
        f"#{row['name']}".replace("`", "'") for row in preview.payload["channels"]
    )
    lines = [note, ""] if note else []
    lines += [
        "Nothing has been sent yet. Press **Send** and the AI service SuperBot uses "
        "(OpenAI or Anthropic) gets this, and nothing else about your server:",
        "",
        "**Your description**",
        f"```\n{preview.description.replace('`', chr(39))}\n```",
        "**Channels by name**",
        f"```\n{names}\n```"
        if names
        else "None. Pick them below if you want better advice.",
    ]
    embed = discord.Embed(
        title="🔎 This is what the AI gets to see",
        description="\n".join(lines),
        color=discord.Color.blurple(),
    )
    other = preview.payload["other_public_channels"]
    embed.add_field(
        name="Also",
        value=(
            f"How many other public channels there are ({other}), whether I can post in "
            "the ones you name, and the list of things SuperBot can post."
        ),
        inline=False,
    )
    embed.add_field(
        name="Never",
        value=(
            "Hidden channels, topics, roles, members, messages, your settings and the "
            "name of your server."
        ),
        inline=False,
    )
    if preview.shortened:
        embed.add_field(
            name="Taken out of your description",
            value="Links, mentions, or the name of something not everybody can see.",
            inline=False,
        )
    return embed


class _NamesMenu(discord.ui.Select):
    """Up to 25 public channels; what is picked here may be named."""

    def __init__(
        self, owner: AskAIPreviewView, page: list[tuple[int, str]], row: int
    ) -> None:
        self.owner = owner
        self.ids = frozenset(channel_id for channel_id, _ in page)
        super().__init__(
            placeholder="Channels the AI may see by name",
            min_values=0,
            max_values=len(page),
            options=[
                discord.SelectOption(
                    label=f"#{name}"[:100],
                    value=str(channel_id),
                    default=channel_id in owner.preview.selected,
                )
                for channel_id, name in page
            ],
            row=row,
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        kept = self.owner.preview.selected - self.ids
        await self.owner.show(interaction, kept | {int(value) for value in self.values})


class AskAIPreviewView(BaseView):
    """Pick the names, see the text, then send it or not."""

    def __init__(
        self,
        author: discord.Member | discord.User,
        *,
        snapshot: guild_snapshot.GuildSnapshot,
        typed: str,
        selected: frozenset[int] = frozenset(),
        timeout: int = 300,
    ) -> None:
        super().__init__(author, public=False, timeout=timeout)
        self.snapshot = snapshot
        self.preview = build(snapshot, selected, typed)
        self._done = False
        self._add_menus()

    def _add_menus(self) -> None:
        for item in [i for i in self.children if isinstance(i, _NamesMenu)]:
            self.remove_item(item)
        public = [(ch.id, ch.name) for ch in choices(self.snapshot)]
        for row, start in enumerate(range(0, min(len(public), MAX_NAMES), _PER_MENU)):
            page = public[start : start + _PER_MENU]
            self.add_item(_NamesMenu(self, page, row))
        self._all.disabled = not public

    def render(self, note: str = "") -> discord.Embed:
        return build_preview_embed(self.preview, note)

    async def show(
        self, interaction: discord.Interaction, selected: frozenset[int]
    ) -> None:
        self.preview = build(self.snapshot, selected, self.preview.typed)
        self._add_menus()
        await interaction.response.edit_message(embed=self.render(), view=self)

    async def _may_go_on(self, interaction: discord.Interaction) -> bool:
        """Once, and only for somebody who is still an administrator."""
        permissions = getattr(interaction.user, "guild_permissions", None)
        guild = interaction.guild
        if guild is None or not (
            getattr(permissions, "administrator", False) is True
            or interaction.user.id == guild.owner_id
        ):
            await interaction.response.send_message(
                "Only administrators can do this. Nothing was sent.", ephemeral=True
            )
            return False
        if self._done:
            await safe_defer(interaction)
            return False
        self._done = True
        return True

    async def _open(
        self, interaction: discord.Interaction, draft: SetupPlanDraft, note: str
    ) -> None:
        from views.setup.ai_review.main_panel import (
            AIReviewPanelView,
            build_ai_review_embed,
        )

        panel = AIReviewPanelView(self._author, draft=draft, snapshot=self.snapshot)
        panel.message = self.message
        await safe_edit(
            interaction,
            content=note,
            embed=build_ai_review_embed(draft),
            view=panel,
        )
        self.stop()

    @discord.ui.button(label="Send", style=discord.ButtonStyle.success, row=3)
    async def _send(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ) -> None:
        del button
        guild = interaction.guild
        shown = self.preview  # a menu may still move while the server is read
        if not await self._may_go_on(interaction) or guild is None:
            return
        if not await safe_defer(interaction):
            self._done = False
            return
        from services.setup_natural_language_advisor import suggest_from_approved

        try:
            now = await guild_snapshot.collect(guild)
            approved: Approved | None = approve(shown, now, interaction.user.id)
            self.snapshot = now
            if approved is None:
                self._done = False
                self.preview = build(now, shown.selected, shown.typed)
                self._add_menus()
                await safe_edit(interaction, embed=self.render(CHANGED), view=self)
                return
            draft = await suggest_from_approved(approved)
        except Exception:
            logger.exception("setup advice: asking the AI failed")
            self._done = False
            await safe_followup(
                interaction,
                content="That didn't work. Nothing in your server was changed.",
                ephemeral=True,
            )
            return
        note = "" if draft.recommendations else NO_IDEAS
        await self._open(
            interaction, draft, note if draft.source == "openai" else NO_ANSWER
        )

    @discord.ui.button(
        label="Name all public channels", style=discord.ButtonStyle.secondary, row=3
    )
    async def _all(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ) -> None:
        del button
        await self.show(interaction, frozenset(ch.id for ch in choices(self.snapshot)))

    @discord.ui.button(label="Without AI", style=discord.ButtonStyle.secondary, row=3)
    async def _without(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ) -> None:
        del button
        if not await self._may_go_on(interaction):
            return
        draft = await DeterministicAdvisor().suggest(self.snapshot)
        await self._open(interaction, draft, NAMES_ONLY)


__all__ = [
    "CHANGED",
    "NAMES_ONLY",
    "NO_ANSWER",
    "AskAIPreviewView",
    "build_preview_embed",
]
