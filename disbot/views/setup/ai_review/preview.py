"""What the AI gets to see, shown before anything is sent.

The screen shows :class:`services.setup_advisor_payload.Preview`, which is the whole of
what would leave the bot. No channel is named until the person picks it. **Send** builds
the text again from the server as it is then; a difference shows the new version instead
of sending.
"""

from __future__ import annotations

import logging
import secrets

import discord

from core.runtime import guild_resources as resources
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
from services.setup_capabilities import public_channel
from services.setup_plan import DeterministicAdvisor, SetupPlanDraft
from views.base import BaseView

logger = logging.getLogger("bot.views.setup.ai_review.preview")

_PER_MENU = 25

NAMES_ONLY = (
    "I looked at the **names** of your channels only. Your description was not used "
    "and nothing was sent to an AI."
)
NO_ANSWER = (
    "AI advice is unknown or unavailable. These suggestions use only the names of your "
    "channels."
)
NO_IDEAS = "Unknown. No AI suggestion could be verified."
CHANGED = "Nothing sent. The preview expired or changed. Check the selection again."


def build_preview_embed(preview: Preview, note: str = "") -> discord.Embed:
    """Everything that would be sent, and what never is."""
    names = " ".join(
        f"#{row['name']}".replace("`", "'") for row in preview.payload["channels"]
    )
    lines = [note, ""] if note else []
    lines += [
        "Nothing has been sent yet for this preview. Press **Send** and the AI service "
        "SuperBot uses "
        "(OpenAI or Anthropic) gets this, and nothing else about your server:",
        "",
        "Your description is discarded. Pick at least one public channel or choose **Without AI**.",
        "**Channels by name**",
        f"```\n{names}\n```" if names else "None selected. Nothing can be sent.",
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
        selected: frozenset[int] = frozenset(),
        timeout: int = 300,
    ) -> None:
        super().__init__(author, public=False, timeout=timeout)
        self.snapshot = snapshot
        self.preview = build(snapshot, selected, actor_id=author.id)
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
        self._send.disabled = not self.preview.named
        self._send.custom_id = secrets.token_hex(16)

    def render(self, note: str = "") -> discord.Embed:
        return build_preview_embed(self.preview, note)

    async def show(
        self, interaction: discord.Interaction, selected: frozenset[int]
    ) -> None:
        if self._done or not self._authorized(interaction):
            await interaction.response.send_message(
                "Preview unavailable. Nothing was sent.", ephemeral=True
            )
            return
        self.preview = build(self.snapshot, selected, actor_id=self._author.id)
        self._add_menus()
        await interaction.response.edit_message(embed=self.render(), view=self)

    def _authorized(self, interaction: discord.Interaction) -> bool:
        guild = interaction.guild
        if (
            guild is None
            or guild.id != self.preview.guild_id
            or interaction.user.id != self.preview.actor_id
        ):
            return False
        member = resources.resolve_member(guild, interaction.user.id)
        return member is not None and (
            member.guild_permissions.administrator is True
            or member.id == guild.owner_id
        )

    def _current(self, interaction: discord.Interaction, shown: Preview) -> bool:
        guild = interaction.guild
        if guild is None or guild.unavailable or not self._authorized(interaction):
            return False
        if (
            self.is_finished()
            or shown is not self.preview
            or not interaction.data
            or interaction.data.get("custom_id") != self._send.custom_id
        ):
            return False
        for row in shown.named:
            channel = resources.resolve_channel(guild, channel_id=row.id)
            if (
                not public_channel(guild, channel)
                or getattr(channel, "name", None) != row.name
            ):
                return False
        return True

    async def _may_go_on(self, interaction: discord.Interaction) -> bool:
        if not self._authorized(interaction):
            await interaction.response.send_message(
                "Only the original administrator in this server can do this. Nothing was sent.",
                ephemeral=True,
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

            if not self._authorized(interaction):
                await safe_followup(
                    interaction,
                    content="Access changed. Nothing was sent.",
                    ephemeral=True,
                )
                self.stop()
                return

            def current() -> bool:
                return self._current(interaction, shown)

            approved: Approved | None = (
                approve(shown, now, interaction.user.id, recheck=current)
                if current()
                else None
            )
            self.snapshot = now
            if approved is None:
                self._done = False
                self.preview = build(
                    now,
                    shown.selected.intersection(ch.id for ch in choices(now)),
                    actor_id=shown.actor_id,
                )
                self._add_menus()
                await safe_edit(interaction, embed=self.render(CHANGED), view=self)
                return
            draft = await suggest_from_approved(approved)
            if not current():
                await safe_followup(
                    interaction,
                    content="Access or channels changed. Advice unknown. Reopen setup.",
                    ephemeral=True,
                )
                self.stop()
                return
        except Exception:
            logger.warning("setup advice: asking the AI failed")
            # A request may have left the bot before an unexpected error.
            # Retire this button even if the message refresh itself fails.
            if not self._authorized(interaction):
                self.stop()
                await safe_followup(
                    interaction,
                    content="Access changed. Advice unavailable. No settings changed.",
                    ephemeral=True,
                )
                return
            self.preview = build(self.snapshot, (), actor_id=self._author.id)
            self._add_menus()
            self._done = False
            await safe_edit(interaction, embed=self.render(), view=self)
            await safe_followup(
                interaction,
                content=(
                    "Advice unavailable. The previous request may have reached the AI. "
                    "No settings changed. Review the preview again before retrying."
                ),
                ephemeral=True,
            )
            return
        note = "" if draft.recommendations else NO_IDEAS
        if draft.dropped and draft.recommendations:
            note = "Some suggestions are unknown and were left out."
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
