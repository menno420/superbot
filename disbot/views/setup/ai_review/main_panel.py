"""Main AI review panel — Phase 9f / Track 5 PR 14.

Aggregate view over a :class:`SetupPlanDraft`:

* Lists the suggestions per feature, with how sure each one is.
* Offers only the buttons that do something for this draft: take the sure
  ones, go through them one by one, drop the AI's, use the names of the
  channels instead, and on to Check changes.
* Without suggestions there are no buttons, only what to do next.

No DB writes, no Discord resource creation. The panel only mutates
the in-memory :class:`AcceptedSet` and the in-memory
:class:`SetupPlanDraft`. The wizard hub (Track 8) consumes the
final accepted set and routes through pipelines.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

import discord

from core.runtime.interaction_helpers import safe_defer, safe_edit
from services.guild_snapshot import GuildSnapshot
from services.setup_change_text import slot_words
from services.setup_plan import (
    DeterministicAdvisor,
    SetupPlanDraft,
    SetupRecommendation,
)
from views.base import BaseView

if TYPE_CHECKING:
    pass

logger = logging.getLogger("bot.views.setup.ai_review.main_panel")

FROM_NAMES = "These come from the names of your channels."
FROM_AI = "An AI suggested these from what you sent. It can be wrong."
NOTHING_YET = "Nothing changes until you check and apply them."
#: How sure a suggestion is: its sign and its word.
SURE = {
    "high": ("🟢", "sure"),
    "medium": ("🟡", "fairly sure"),
    "low": ("⚪", "not sure"),
}


@dataclass
class AcceptedSet:
    """Mutable container of recommendations the operator has accepted.

    Lives on the view; the wizard hub reads :attr:`recommendations`
    after the operator closes the review panel.
    """

    recommendations: list[SetupRecommendation] = field(default_factory=list)

    def add(self, rec: SetupRecommendation) -> bool:
        """Add ``rec`` if not already accepted. Returns True if added."""
        key = (rec.subsystem, rec.binding_name)
        if any((r.subsystem, r.binding_name) == key for r in self.recommendations):
            return False
        self.recommendations.append(rec)
        return True

    def add_many(
        self,
        recs: tuple[SetupRecommendation, ...] | list[SetupRecommendation],
    ) -> int:
        added = 0
        for rec in recs:
            if self.add(rec):
                added += 1
        return added

    def clear(self) -> None:
        self.recommendations.clear()

    def remove(self, subsystem: str, binding_name: str) -> bool:
        for i, rec in enumerate(self.recommendations):
            if rec.subsystem == subsystem and rec.binding_name == binding_name:
                del self.recommendations[i]
                return True
        return False

    def contains(self, rec: SetupRecommendation) -> bool:
        return any(
            (r.subsystem, r.binding_name) == (rec.subsystem, rec.binding_name)
            for r in self.recommendations
        )

    @property
    def count(self) -> int:
        return len(self.recommendations)


def target_words(rec: SetupRecommendation) -> str:
    sign = {"channel": "#", "role": "@"}.get(rec.target_kind, "")
    if rec.mode == "create":
        return f"new {rec.target_kind} **{sign}{rec.target_name}**"
    return f"**{sign}{rec.target_name}**"


def _empty_embed(draft: SetupPlanDraft) -> discord.Embed:
    """No suggestions: why, and what to do now."""
    if draft.dropped:
        why = (
            "Some channels look right by their name, but would not work: I can't post "
            "there, or members can read a log that is for staff."
        )
    else:
        why = "I can't tell from your channels what each one is for."
    return discord.Embed(
        title="No suggestions",
        description=(
            f"{why}\n\n**What now?** Type `/setup`. It takes you through welcome "
            "messages, the spam filter, logs and more, and you choose the channels."
        ),
        color=discord.Color.dark_grey(),
    )


def build_ai_review_embed(draft: SetupPlanDraft) -> discord.Embed:
    """Render the aggregate review embed for a draft."""
    if not draft.recommendations:
        return _empty_embed(draft)
    count = len(draft.recommendations)
    by_ai = any(rec.source == "openai" for rec in draft.recommendations)
    embed = discord.Embed(
        title=f"💡 {count} suggestion{'' if count == 1 else 's'} for your server",
        description=f"{FROM_AI if by_ai else FROM_NAMES} {NOTHING_YET}",
        color=(
            discord.Color.green()
            if draft.by_confidence("high")
            else discord.Color.gold()
        ),
    )

    groups: dict[str, list[str]] = {}
    for rec in draft.recommendations:
        group, what = slot_words(rec)
        sign, sure = SURE[rec.confidence]
        groups.setdefault(group, []).append(
            f"{sign} {what} → {target_words(rec)} · {sure}\n{rec.reason}",
        )
    for group in sorted(groups):
        value = "\n".join(groups[group])
        if len(value) > 1000:
            value = value[:997] + "..."
        embed.add_field(name=group, value=value, inline=False)

    if left_out := len(draft.dropped):
        embed.add_field(
            name="Left out",
            value=(
                f"{left_out} suggestion{'' if left_out == 1 else 's'} that would not "
                "work here, or that I could not check."
            ),
            inline=False,
        )
    return embed


class AIReviewPanelView(BaseView):
    """Aggregate AI-review panel.

    Owns the active :class:`SetupPlanDraft` and the
    :class:`AcceptedSet`. Buttons mutate one or both; the wizard
    hub reads :attr:`accepted` after the operator closes the
    panel.
    """

    def __init__(
        self,
        author: discord.Member | discord.User,
        *,
        draft: SetupPlanDraft,
        snapshot: GuildSnapshot | None = None,
        accepted: AcceptedSet | None = None,
        public: bool = False,
        timeout: int = 180,
    ) -> None:
        super().__init__(author, public=public, timeout=timeout)
        self.draft = draft
        self.snapshot = snapshot
        self.accepted = accepted if accepted is not None else AcceptedSet()
        self.last_status: str | None = None  # last action label for embed
        self._offer()

    def _offer(self) -> None:
        """Show only the buttons that do something for this draft."""
        recs = self.draft.recommendations
        by_ai = any(rec.source == "openai" for rec in recs)
        for button, useful in (
            (self._accept_high, bool(self.draft.by_confidence("high"))),
            (self._review_each, bool(recs)),
            (self._reject_ai, by_ai),
            (self._rerun_deterministic, by_ai and self.snapshot is not None),
            (self._stage_final, bool(recs)),
        ):
            self.remove_item(button)
            if useful:
                self.add_item(button)

    def _refresh_embed(self) -> discord.Embed:
        embed = build_ai_review_embed(self.draft)
        if self.last_status:
            embed.set_footer(text=self.last_status)
        return embed

    async def _rerender(self, interaction: discord.Interaction) -> None:
        self._offer()
        try:
            await interaction.response.edit_message(
                embed=self._refresh_embed(),
                view=self,
            )
        except discord.HTTPException:
            logger.warning(
                "AIReviewPanelView._rerender: edit_message failed.",
            )

    @discord.ui.button(
        label="Accept the sure ones",
        style=discord.ButtonStyle.success,
    )
    async def _accept_high(
        self,
        interaction: discord.Interaction,
        button: discord.ui.Button,
    ) -> None:
        del button
        high = self.draft.by_confidence("high")
        added = self.accepted.add_many(high)
        self.last_status = (
            f"{added} accepted now, {self.accepted.count} in total. "
            "Next: Check changes."
        )
        await self._rerender(interaction)

    @discord.ui.button(
        label="One by one",
        style=discord.ButtonStyle.primary,
    )
    async def _review_each(
        self,
        interaction: discord.Interaction,
        button: discord.ui.Button,
    ) -> None:
        del button
        if not self.draft.recommendations:
            await interaction.response.send_message(
                "There are no suggestions to go through; the list is empty.",
                ephemeral=True,
            )
            return
        from views.setup.ai_review.per_recommendation import (
            PerRecommendationView,
            build_per_recommendation_embed,
        )

        per_view = PerRecommendationView(
            self._author,
            draft=self.draft,
            accepted=self.accepted,
            index=0,
            parent_view=self,
            public=self._public,
            timeout=self.timeout,
        )
        await interaction.response.edit_message(
            embed=build_per_recommendation_embed(self.draft, 0, self.accepted),
            view=per_view,
        )

    @discord.ui.button(
        label="Remove the AI's",
        style=discord.ButtonStyle.danger,
    )
    async def _reject_ai(
        self,
        interaction: discord.Interaction,
        button: discord.ui.Button,
    ) -> None:
        del button
        surviving = tuple(r for r in self.draft.recommendations if r.source != "openai")
        removed = len(self.draft.recommendations) - len(surviving)
        self.draft = SetupPlanDraft(
            recommendations=surviving,
            dropped=self.draft.dropped,
            source="deterministic" if removed else self.draft.source,
        )
        # Also strip rejected AI items from the accepted set.
        self.accepted.recommendations = [
            r for r in self.accepted.recommendations if r.source != "openai"
        ]
        self.last_status = (
            f"{removed} from the AI removed. {self.accepted.count} accepted."
        )
        await self._rerender(interaction)

    @discord.ui.button(
        label="Use channel names only",
        style=discord.ButtonStyle.secondary,
    )
    async def _rerun_deterministic(
        self,
        interaction: discord.Interaction,
        button: discord.ui.Button,
    ) -> None:
        del button
        if self.snapshot is None:
            await interaction.response.send_message(
                "There is no snapshot of your channels here. Open the suggestions again.",
                ephemeral=True,
            )
            return
        deterministic = DeterministicAdvisor()
        try:
            self.draft = await deterministic.suggest(self.snapshot)
        except Exception:
            logger.exception(
                "AIReviewPanelView._rerun_deterministic: advisor.suggest failed",
            )
            await interaction.response.send_message(
                "That didn't work. Your suggestions are still the same.",
                ephemeral=True,
            )
            return
        # Drop any AI-sourced accepted items so the accepted set
        # stays consistent with the new deterministic-only draft.
        self.accepted.recommendations = [
            r for r in self.accepted.recommendations if r.source != "openai"
        ]
        self.last_status = (
            f"Now from channel names only. {self.accepted.count} accepted."
        )
        await self._rerender(interaction)

    @discord.ui.button(
        label="Check changes ▶",
        style=discord.ButtonStyle.success,
        row=1,
    )
    async def _stage_final(
        self,
        interaction: discord.Interaction,
        button: discord.ui.Button,
    ) -> None:
        """Stage the accepted recommendations into the per-guild draft and
        open the draft-driven :class:`FinalReviewView`.

        This is the single apply path: Smart Suggestions no longer dead-ends
        on an in-memory ``AcceptedSet``.  The accepted recommendations are
        adapted to :class:`SetupOperation` objects and written through
        :func:`services.setup_draft.replace_recommended_for_section` (the
        sole writer of ``staging_kind='recommended'``), so they show up in
        Final Review alongside anything staged from wizard sections and
        apply through the same audited dispatcher.
        """
        del button
        guild = interaction.guild
        guild_id = interaction.guild_id
        member = interaction.user
        if guild is None or guild_id is None or not isinstance(member, discord.Member):
            await interaction.response.send_message(
                "This can only be used in a server.",
                ephemeral=True,
            )
            return
        if not self.accepted.recommendations:
            await interaction.response.send_message(
                "Accept at least one suggestion first, with **Accept the sure ones** "
                "or **One by one**.",
                ephemeral=True,
            )
            return

        from services import setup_access, setup_draft, setup_session
        from services.setup_operations import operations_from_recommendations

        try:
            session = await setup_session.resume_session(guild_id)
        except Exception:
            logger.exception("AIReviewPanelView._stage_final: resume failed")
            session = None
        if not setup_access.can_apply_setup(member, session):
            await interaction.response.send_message(
                "Only the server owner, or an admin the owner chose with "
                "`/setup-delegate`, can change this server's setup.",
                ephemeral=True,
            )
            return

        ops = operations_from_recommendations(list(self.accepted.recommendations))
        try:
            await setup_draft.replace_recommended_for_section(
                guild_id,
                "suggestions",
                ops,
                actor_id=member.id,
                labels={
                    idx: f"[suggestions] {op.subsystem}.{op.kind}"
                    for idx, op in enumerate(ops)
                },
            )
        except Exception:
            logger.exception("AIReviewPanelView._stage_final: staging failed")
            await interaction.response.send_message(
                "I could not save what you accepted. Nothing was changed; try again.",
                ephemeral=True,
            )
            return

        from views.setup.final_review import load_final_review

        if interaction.guild is None or not await safe_defer(interaction):
            return
        embed, final = await load_final_review(member, interaction.guild)
        await safe_edit(interaction, embed=embed, view=final)


__all__ = [
    "AIReviewPanelView",
    "AcceptedSet",
    "build_ai_review_embed",
    "target_words",
]
