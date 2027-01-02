"""Check changes — the only place where prepared setup changes are applied.

The person sees what each change does, now and after; **Apply** sends each row
of the draft through :mod:`services.setup_operations` in phase order:

1. new channels, roles and categories
2. bindings
3. settings
4. cleanup, features per channel, role tiers
5. automatic posts (added switched off), then switched on or off

What holds:

* The view applies exactly the draft rows it showed.  If one of them was
  edited or removed since, nothing runs and the current draft is shown.
* A row leaves the draft as soon as it has been applied, so a retry or a
  second open review cannot run it again (BUG-0038).  Rows staged later
  stay and are mentioned (BUG-0037).
* One change that fails does not stop the others.
* One apply at a time per server
  (:func:`services.setup_operations.acquire_setup_apply_lock`).
* The setup is marked complete only when every row succeeded and the draft
  is empty.  What did not work stays, and the recovery view retries only that.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

import discord

from core.runtime.interaction_helpers import safe_defer, safe_edit, safe_followup
from services import setup_access, setup_draft, setup_session
from services.setup_change_text import ChangeText, describe_all
from services.setup_operations import (
    SetupApplyInProgressError,
    acquire_setup_apply_lock,
    apply_operations,
)
from utils.ux_patterns.states import State
from views.base import BaseView
from views.setup import controls
from views.setup.changes import (
    all_changes_blocked,
    busy_embed,
    check_embed,
    one_embed,
    plural,
    result_embed,
)

if TYPE_CHECKING:
    from services.setup_draft import DraftOperationRow

logger = logging.getLogger("bot.views.setup.final_review")

#: Discord limits edits; a long list still moves often enough.
_SECONDS_BETWEEN_EDITS = 2.0

Reopen = Callable[[discord.Interaction], Awaitable[None]]


async def _gate_apply(interaction: discord.Interaction) -> bool:
    """Reject callers who don't satisfy ``can_apply_setup`` now.

    Module-level helper shared by :class:`FinalReviewView` and
    :class:`PartialApplyRecoveryView`.  The :class:`BaseView` author
    gate already restricts the panel to the user who opened it, but
    this layer re-checks the access tier against a fresh
    :class:`SetupSession` so a delegated admin who lost delegation
    between opening Final Review and pressing the button cannot
    apply.
    """
    member = interaction.user
    if not isinstance(member, discord.Member):
        await interaction.response.send_message(
            "Use this from inside the server.",
            ephemeral=True,
        )
        return False
    session = None
    guild_id = interaction.guild_id
    if guild_id is not None:
        try:
            session = await setup_session.resume_session(guild_id)
        except Exception:
            logger.exception("final_review._gate_apply: resume failed")
            session = None
    if not setup_access.can_apply_setup(member, session):
        await interaction.response.send_message(
            "Only the server owner, or an admin the owner chose with "
            "`/setup-delegate`, can change this server's setup.",
            ephemeral=True,
        )
        return False
    return True


@dataclass
class ApplySummary:
    """What happened to the rows on screen, in the words of the screen."""

    applied: list[str] = field(default_factory=list)
    failed: list[str] = field(default_factory=list)
    #: Shown draft rows that did not succeed: what a retry runs.
    unfinished: list[DraftOperationRow] = field(default_factory=list)
    #: Changes staged after the review was opened; still in the draft.
    waiting: int = 0
    warnings: list[str] = field(default_factory=list)
    #: Draft retirement was unconfirmed; require a fresh review, not Retry.
    interrupted: bool = False


async def load_final_review(
    author: discord.Member | discord.User,
    guild: discord.Guild,
    *,
    on_back: Reopen | None = None,
) -> tuple[discord.Embed, FinalReviewView]:
    """The check screen of the server's draft, for every place that opens it."""
    try:
        rows = await setup_draft.list_rows(guild.id)
        texts = await describe_all([row.op for row in rows], guild)
    except Exception:
        logger.exception("load_final_review: could not read the draft")
        embed = discord.Embed(
            title=State.UNKNOWN.says("I could not read your prepared changes"),
            description="Nothing was applied or lost. Open this again in a moment.",
            color=State.UNKNOWN.color,
        )
        return embed, FinalReviewView(author, on_back=on_back)
    view = FinalReviewView(author, rows=rows, texts=texts, on_back=on_back)
    return check_embed(texts), view


class _DraftView(BaseView):
    """What the check, one-by-one and recovery screens share."""

    def __init__(
        self,
        author: discord.Member | discord.User,
        *,
        rows: list[DraftOperationRow] | None = None,
        texts: list[ChangeText] | None = None,
        on_back: Reopen | None = None,
        timeout: int = 300,
    ) -> None:
        super().__init__(author, public=False, timeout=timeout)
        self.rows: list[DraftOperationRow] = list(rows or ())
        self.texts: list[ChangeText] = list(texts or ())
        self.on_back = on_back
        self.summary: ApplySummary | None = None
        controls.track(self, author)

    @property
    def ops(self) -> list[Any]:
        """The changes on screen, in draft order."""
        return [row.op for row in self.rows]

    async def _apply_rows(self, interaction: discord.Interaction) -> None:
        """Gate, lock and apply what is on screen."""
        guild = interaction.guild
        if guild is None:
            await interaction.response.send_message(
                "This can only be used in a server.", ephemeral=True
            )
            return
        if not await _gate_apply(interaction):
            return
        try:
            async with acquire_setup_apply_lock(guild.id):
                if not await safe_defer(interaction):
                    return
                await self._run_apply(interaction, guild=guild)
        except SetupApplyInProgressError:
            await interaction.response.send_message(
                "Changes are already being applied here. Wait for the result.",
                ephemeral=True,
            )

    async def _run_apply(
        self,
        interaction: discord.Interaction,
        *,
        guild: discord.Guild,
    ) -> None:
        """Runs under the lock, after the press was answered."""
        if not await self._still_as_shown(interaction, guild):
            return
        shown = 0.0

        async def progress(done: int, total: int) -> None:
            nonlocal shown
            if total > 1 and time.monotonic() - shown >= _SECONDS_BETWEEN_EDITS:
                shown = time.monotonic()
                await safe_edit(
                    interaction, embed=busy_embed(done, total), view=discord.ui.View()
                )

        summary = await _apply_rows_in_order(
            self.rows,
            guild=guild,
            actor=interaction.user,
            texts=self.texts,
            progress=progress,
        )
        waiting = await _newer_rows(guild.id, self.rows)
        if waiting is None:
            summary.warnings.insert(0, _READ_FAILED)
        else:
            summary.waiting = waiting
        self.summary = summary
        view: discord.ui.View
        if summary.interrupted:
            view = _CheckAgainView(self._author, on_back=self.on_back)
        elif summary.failed:
            # Apply order can differ from draft order. Keep each comparison
            # paired with its own failed row on the retry screen.
            by_id = {
                row.id: text for row, text in zip(self.rows, self.texts, strict=False)
            }
            view = PartialApplyRecoveryView(
                self._author,
                rows=summary.unfinished,
                texts=[by_id[row.id] for row in summary.unfinished if row.id in by_id],
                on_back=self.on_back,
            )
        elif summary.waiting or summary.warnings:
            # Not finished: the note on screen says where to go on.
            view = _CheckAgainView(self._author, on_back=self.on_back)
        else:
            try:
                await setup_session.mark_complete(guild.id)
                controls.retire(guild.id)
            except Exception:
                logger.exception("final_review: mark_complete failed")
                summary.warnings.insert(0, _FINISH_FAILED)
                view = _CheckAgainView(self._author, on_back=self.on_back)
            else:
                view = await _completion_controls(interaction, guild, self._author)
        await safe_edit(
            interaction,
            embed=result_embed(
                summary.applied,
                summary.failed,
                waiting=summary.waiting,
                warnings=summary.warnings,
            ),
            view=view,
        )

    async def _still_as_shown(
        self,
        interaction: discord.Interaction,
        guild: discord.Guild,
    ) -> bool:
        """Every row on screen is still in the draft, unchanged.

        Otherwise show the draft as it is now, so nobody applies a change
        another admin edited, removed or already applied.
        """
        try:
            # A second admin can change live settings without editing the draft.
            # Compare before the first write so a stale batch stays together.
            current = await describe_all(self.ops, guild) if self.texts else []
            now = await setup_draft.list_rows(guild.id)
        except Exception:
            logger.exception("final_review: draft read failed before apply")
            await safe_followup(
                interaction,
                "I could not read your prepared changes. Nothing was applied. "
                "Try again in a moment.",
                ephemeral=True,
            )
            return False
        if any(text.read_failed for text in current):
            await safe_followup(
                interaction,
                "I couldn't check the current server settings. Nothing was applied. "
                "Try again or leave the unreadable change out under One by one.",
                ephemeral=True,
            )
            return False
        if current == self.texts and _versions(self.rows) <= _versions(now):
            return True
        embed, fresh = await load_final_review(
            self._author, guild, on_back=self.on_back
        )
        embed.description = (
            "**This changed since you opened it.** Nothing was applied. Here is "
            f"what is prepared now.\n\n{embed.description or ''}"
        )
        await safe_edit(interaction, embed=embed, view=fresh)
        return False

    async def _go_back(self, interaction: discord.Interaction) -> None:
        """To the setup step this was opened from, or close it."""
        self.stop()
        if self.on_back is not None:
            await self.on_back(interaction)
            return
        for child in self.children:
            child.disabled = True  # type: ignore[attr-defined]
        await interaction.response.edit_message(
            content="Closed. Nothing was applied, and your changes are still prepared.",
            view=self,
        )

    async def _show_check(self, interaction: discord.Interaction) -> None:
        if interaction.guild is None or not await safe_defer(interaction):
            return
        embed, view = await load_final_review(
            self._author, interaction.guild, on_back=self.on_back
        )
        await safe_edit(interaction, embed=embed, view=view)
        self.stop()


class FinalReviewView(_DraftView):
    """Apply everything on screen, or look at the changes one by one."""

    def __init__(
        self,
        author: discord.Member | discord.User,
        *,
        rows: list[DraftOperationRow] | None = None,
        texts: list[ChangeText] | None = None,
        on_back: Reopen | None = None,
    ) -> None:
        super().__init__(author, rows=rows, texts=texts, on_back=on_back)
        self._apply.disabled = not self.rows
        self._each.disabled = not any(t.changes for t in self.texts)
        count = sum(text.changes for text in self.texts)
        if self.rows and self.texts:
            self._apply.label = f"Apply {plural(count)}" if count else "Clear the list"
        if all_changes_blocked(self.texts):
            self._apply.disabled = True
            self._apply.style = discord.ButtonStyle.secondary
            self._apply.label = "Cannot apply yet"

    @discord.ui.button(
        label="Apply",
        style=discord.ButtonStyle.success,
        custom_id="setup_final_review:apply",
    )
    async def _apply(
        self,
        interaction: discord.Interaction,
        button: discord.ui.Button,
    ) -> None:
        del button
        await self._apply_rows(interaction)

    @discord.ui.button(
        label="One by one",
        style=discord.ButtonStyle.secondary,
        custom_id="setup_final_review:each",
    )
    async def _each(
        self,
        interaction: discord.Interaction,
        button: discord.ui.Button,
    ) -> None:
        del button
        if not any(t.changes for t in self.texts):
            await interaction.response.send_message(
                "These choices are already saved.", ephemeral=True
            )
            return
        view = OneByOneView(
            self._author, rows=self.rows, texts=self.texts, on_back=self.on_back
        )
        await interaction.response.edit_message(embed=view.render(), view=view)
        self.stop()

    @discord.ui.button(
        label="🔎 Can this work?",
        style=discord.ButtonStyle.secondary,
        custom_id="setup_final_review:ai_review",
    )
    async def _check_draft(
        self,
        interaction: discord.Interaction,
        button: discord.ui.Button,
    ) -> None:
        """Check each prepared change against the server; changes nothing."""
        del button
        guild = interaction.guild
        if guild is None:
            await interaction.response.send_message(
                "This can only be used in a server.", ephemeral=True
            )
            return
        from services.setup_advisor_review import review_draft
        from views.setup.changes import checked_embed

        # Keep diagnostics private on a public prefix wizard.
        private = bool(interaction.message and interaction.message.flags.ephemeral)
        if not await safe_defer(
            interaction, ephemeral=not private, thinking=not private
        ):
            return
        try:
            now = await setup_draft.list_rows(guild.id)
        except Exception:
            logger.exception("final_review: could not read the draft to check it")
            await safe_followup(
                interaction,
                content="I could not read your prepared changes, so I checked nothing.",
                ephemeral=True,
            )
            return
        review = await review_draft(guild, [row.op for row in now])
        same = [(r.id, r.op) for r in now] == [(r.id, r.op) for r in self.rows]
        embed = checked_embed(review, same=same)
        if private:
            result = _CheckAgainView(self._author, on_back=self.on_back)
            if await safe_edit(interaction, embed=embed, view=result):
                self.stop()
                return
        await safe_followup(interaction, embed=embed, ephemeral=True)

    @discord.ui.button(
        label="Back",
        style=discord.ButtonStyle.secondary,
        custom_id="setup_final_review:back",
    )
    async def _back(
        self,
        interaction: discord.Interaction,
        button: discord.ui.Button,
    ) -> None:
        del button
        await self._go_back(interaction)


class OneByOneView(_DraftView):
    """Page through the changes; leave one out."""

    def __init__(
        self,
        author: discord.Member | discord.User,
        *,
        rows: list[DraftOperationRow],
        texts: list[ChangeText],
        on_back: Reopen | None = None,
        at: int = 0,
    ) -> None:
        super().__init__(author, rows=rows, texts=texts, on_back=on_back)
        self.indices = [i for i, t in enumerate(self.texts) if t.changes]
        self.at = next((i for i in self.indices if i >= at), self.indices[-1])
        self._previous.disabled = self.at == self.indices[0]
        self._next.disabled = self.at == self.indices[-1]

    def render(self) -> discord.Embed:
        return one_embed(
            self.texts[self.at], self.indices.index(self.at) + 1, len(self.indices)
        )

    async def _turn(self, interaction: discord.Interaction, at: int) -> None:
        view = OneByOneView(
            self._author,
            rows=self.rows,
            texts=self.texts,
            on_back=self.on_back,
            at=at,
        )
        await interaction.response.edit_message(embed=view.render(), view=view)
        self.stop()

    @discord.ui.button(label="◀ Previous", style=discord.ButtonStyle.secondary)
    async def _previous(
        self, interaction: discord.Interaction, _: discord.ui.Button
    ) -> None:
        await self._turn(interaction, self.indices[self.indices.index(self.at) - 1])

    @discord.ui.button(label="Next ▶", style=discord.ButtonStyle.secondary)
    async def _next(
        self, interaction: discord.Interaction, _: discord.ui.Button
    ) -> None:
        await self._turn(interaction, self.at + 1)

    @discord.ui.button(label="Leave this out", style=discord.ButtonStyle.secondary)
    async def _leave_out(
        self, interaction: discord.Interaction, _: discord.ui.Button
    ) -> None:
        if interaction.guild is None or not await _gate_apply(interaction):
            return
        if not await safe_defer(interaction):
            return
        try:
            await setup_draft.discard(interaction.guild.id, [self.rows[self.at]])
        except Exception:
            logger.exception("final_review: leaving a change out failed")
            await safe_followup(
                interaction,
                "I could not leave this out. Nothing changed. Try again in a moment.",
                ephemeral=True,
            )
            return
        rows = self.rows[: self.at] + self.rows[self.at + 1 :]
        texts = self.texts[: self.at] + self.texts[self.at + 1 :]
        if not any(t.changes for t in texts):
            await self._show_check(interaction)
            return
        view = OneByOneView(
            self._author, rows=rows, texts=texts, on_back=self.on_back, at=self.at
        )
        await safe_edit(interaction, embed=view.render(), view=view)
        self.stop()

    @discord.ui.button(label="All changes", style=discord.ButtonStyle.primary, row=1)
    async def _all(
        self, interaction: discord.Interaction, _: discord.ui.Button
    ) -> None:
        await self._show_check(interaction)


class _CheckAgainView(_DraftView):
    """After applying, when somebody added something in the meantime."""

    @discord.ui.button(label="Check changes", style=discord.ButtonStyle.primary)
    async def _check(
        self, interaction: discord.Interaction, _: discord.ui.Button
    ) -> None:
        await self._show_check(interaction)


# Canonical apply order (matches the wizard's per-feature contract).
# Phases run sequentially; per-op isolation inside each phase remains
# the responsibility of :func:`services.setup_operations.apply_operations`.
_PHASE_ORDER: tuple[tuple[str, frozenset[str]], ...] = (
    (
        "resource_provisioning",
        frozenset({"create_channel", "create_role", "create_category"}),
    ),
    (
        "binding_mutation",
        frozenset(
            {
                "bind_channel",
                "bind_role",
                "bind_category",
                "bind_thread",
                "bind_member",
                "clear_binding",
            },
        ),
    ),
    ("settings_mutation", frozenset({"set_setting"})),
    ("cleanup_policy", frozenset({"set_cleanup_policy"})),
    ("cog_routing", frozenset({"set_cog_routing"})),
    ("role_threshold", frozenset({"set_role_threshold"})),
    ("automation_add", frozenset({"add_automation_rule"})),
    (
        "automation_toggle",
        frozenset({"enable_automation_rule", "disable_automation_rule"}),
    ),
)


def _sort_ops_for_apply(
    ops: list[Any],
    *,
    op_of: Callable[[Any], Any] = lambda op: op,
) -> list[Any]:
    """Return ``ops`` partitioned by the canonical phase order.

    The dispatcher is happy to take any order, but Final Review applies
    in phase order so resource creation can complete before the
    binding ops that point at the new resources.  Unknown kinds end up
    in a final "other" bucket and surface as ``not_yet_implemented``.
    """
    buckets: dict[int, list[Any]] = {i: [] for i in range(len(_PHASE_ORDER) + 1)}
    for op in ops:
        kind = getattr(op_of(op), "kind", "")
        placed = False
        for idx, (_, kinds) in enumerate(_PHASE_ORDER):
            if kind in kinds:
                buckets[idx].append(op)
                placed = True
                break
        if not placed:
            buckets[len(_PHASE_ORDER)].append(op)
    return [op for idx in sorted(buckets) for op in buckets[idx]]


def _versions(rows: list[DraftOperationRow]) -> set[tuple[int, int]]:
    """``id`` names the slot, ``seq`` this version of it."""
    return {(row.id, row.seq) for row in rows}


_READ_FAILED = (
    "I couldn't check what is still prepared. Open Check changes and compare "
    "with the server before applying anything else."
)
_FINISH_FAILED = "I couldn't confirm setup is finished. Reopen /setup to check."


async def _newer_rows(guild_id: int, known: list[DraftOperationRow]) -> int | None:
    """Count unreviewed changes. An unavailable draft is not an empty draft."""
    try:
        return len(_versions(await setup_draft.list_rows(guild_id)) - _versions(known))
    except Exception:
        logger.exception("final_review: draft read failed after apply")
        return None


async def _why_not(row: DraftOperationRow, guild: Any) -> str:
    """Look again after a failure: often a permission says why."""
    try:
        text = (await describe_all([row.op], guild))[0]
    except Exception:  # noqa: BLE001 — the reason is extra
        logger.exception("final_review: no reason for a failed change")
        return ""
    return text.blocked


async def _apply_rows_in_order(
    rows: list[DraftOperationRow],
    *,
    guild: Any,
    actor: Any,
    texts: list[ChangeText] | None = None,
    progress: Callable[[int, int], Awaitable[None]] | None = None,
) -> ApplySummary:
    """Apply draft rows in canonical phase order, one at a time.

    Retire each committed version before the next dispatch. This is a separate
    write, so stop if a subsequent review might still include the same row.
    """
    named = dict(zip([row.id for row in rows], texts or (), strict=False))
    summary = ApplySummary()
    total = sum(row.id not in named or named[row.id].changes for row in rows)
    number = 0
    for row in _sort_ops_for_apply(rows, op_of=lambda r: r.op):
        text = named.get(row.id)
        # "Clear the list" retires the draft only. Writing even an equal
        # value could turn an inherited default into a permanent override.
        if text is None or text.changes:
            if progress is not None:
                await progress(number, total)
            number += 1
            batch = await apply_operations([row.op], guild=guild, actor=actor)
            name = text.line() if text else batch.results[0].label
            if batch.saved_with_warning:
                title = text.title if text else row.op.setting_name or "Setting"
                summary.warnings.append(f"{title}: {batch.results[0].warning}")
            elif not batch.applied:
                logger.warning(
                    "setup change failed (guild=%s, kind=%s)", guild.id, row.op.kind
                )
                why = await _why_not(row, guild)
                title = text.title if text else name
                summary.failed.append(f"{title}: {why or 'something went wrong here'}")
                summary.unfinished.append(row)
                continue
            else:
                summary.applied.append(name)
        try:
            await setup_draft.discard(guild.id, [row])
        except Exception:
            logger.exception(
                "final_review: discard unconfirmed for row %s (guild=%s)",
                row.id,
                guild.id,
            )
            title = text.title if text else "An applied change"
            summary.warnings.insert(
                0,
                f"{title} may still be prepared. Check the server and leave "
                "that change out if already applied. Remaining changes were not applied.",
            )
            summary.interrupted = True
            break
    return summary


class PartialApplyRecoveryView(_DraftView):
    """After a partly failed apply: only what did not work is left.

    * **Try again** applies those rows, and nothing else.
    * **Leave them** drops them and finishes. Without this, a change that can
      never work would keep the setup unfinished forever.
    * **Not now** keeps them prepared.
    """

    @discord.ui.button(label="Try again", style=discord.ButtonStyle.primary)
    async def _retry(
        self,
        interaction: discord.Interaction,
        button: discord.ui.Button,
    ) -> None:
        del button
        # Keep the original comparison until the locked check, just like Apply.
        await self._apply_rows(interaction)

    @discord.ui.button(label="Leave them", style=discord.ButtonStyle.secondary)
    async def _finish_anyway(
        self,
        interaction: discord.Interaction,
        button: discord.ui.Button,
    ) -> None:
        """Drop what did not work and finish."""
        del button
        guild = interaction.guild
        if guild is None:
            await interaction.response.send_message(
                "This can only be used in a server.", ephemeral=True
            )
            return
        if not await _gate_apply(interaction):
            return
        try:
            dropped = await setup_draft.discard(guild.id, self.rows)
        except Exception:
            logger.exception("PartialApplyRecoveryView: discard failed")
            await interaction.response.send_message(
                "I could not drop these changes. They are still prepared, "
                "not applied. Try again in a moment.",
                ephemeral=True,
            )
            return
        waiting = await _newer_rows(guild.id, [])
        problem = _READ_FAILED if waiting is None else ""
        if waiting == 0:
            try:
                await setup_session.mark_complete(guild.id)
                controls.retire(guild.id)
            except Exception:
                logger.exception("PartialApplyRecoveryView: mark_complete failed")
                problem = _FINISH_FAILED
        state = State.PARTLY if problem else State.OFF
        embed = result_embed([], [], waiting=waiting or 0)
        embed.title = state.says(f"{plural(dropped)} left out")
        embed.description = problem or "What worked stays. Use `/setup` to look again."
        embed.color = state.color
        await interaction.response.edit_message(
            embed=embed,
            view=(
                _CheckAgainView(self._author, on_back=self.on_back)
                if waiting or problem
                else discord.ui.View()
            ),
        )
        self.stop()

    @discord.ui.button(label="Not now", style=discord.ButtonStyle.secondary)
    async def _cancel(
        self,
        interaction: discord.Interaction,
        button: discord.ui.Button,
    ) -> None:
        del button
        await self._go_back(interaction)


async def _completion_controls(
    interaction: discord.Interaction,
    guild: discord.Guild,
    author: discord.Member | discord.User,
) -> discord.ui.View:
    """A private reply in an ordinary channel has no workspace to remove."""
    from services.setup_channel import workspace_is_private

    empty = discord.ui.View()
    if not isinstance(interaction.channel, discord.TextChannel):
        return empty
    try:
        session = await setup_session.resume_session(guild.id)
        channel = interaction.channel
        if (
            session is None
            or session.setup_status != "complete"
            or session.setup_channel_id != channel.id
            or guild.me is None
            or not workspace_is_private(guild, channel, session)
            or channel.permissions_for(guild.me).manage_channels is not True
        ):
            return empty
    except Exception:
        logger.exception("Could not verify the completed setup workspace")
        return empty
    view = SetupCompleteView(author)
    controls.track(view, author)
    return view


class SetupCompleteView(BaseView):
    """Post-apply view shown when Final Review applies cleanly.

    Phase 8 of the setup-wizard plan.  Two buttons:

    * **Delete now** — calls
      :func:`services.setup_channel.cleanup_setup_channel_after_completion`.
      On success the embed flips to "Setup channel deleted" and the
      view stops; on a guard failure the operator sees an ephemeral
      with the typed reason and the buttons stay clickable.
    * **Keep setup channel** — closes the view without deletion; the
      channel stays around for the next ``/setup``.

    Both buttons re-check :func:`services.setup_access.can_apply_setup`
    against a fresh session snapshot.  The plan explicitly forbids
    showing these buttons on the partial-failure / recovery branch —
    :meth:`FinalReviewView._run_apply` only mounts this view on the
    ``full_success and self.ops`` branch.
    """

    def __init__(
        self,
        author: discord.Member | discord.User,
        *,
        timeout: int = 300,
    ) -> None:
        super().__init__(author, public=False, timeout=timeout)
        self._populate_buttons()

    def _populate_buttons(self) -> None:
        delete_btn: discord.ui.Button = discord.ui.Button(  # type: ignore[var-annotated]
            label="Delete the setup channel",
            style=discord.ButtonStyle.secondary,
            custom_id="setup_complete:delete",
            row=0,
        )
        delete_btn.callback = self._on_delete  # type: ignore[method-assign]
        self.add_item(delete_btn)

        keep_btn: discord.ui.Button = discord.ui.Button(  # type: ignore[var-annotated]
            label="Keep it",
            style=discord.ButtonStyle.secondary,
            custom_id="setup_complete:keep",
            row=0,
        )
        keep_btn.callback = self._on_keep  # type: ignore[method-assign]
        self.add_item(keep_btn)

    async def _on_delete(self, interaction: discord.Interaction) -> None:
        if not await _gate_apply(interaction):
            return
        guild = interaction.guild
        if guild is None:
            await interaction.response.send_message(
                "This can only be used in a server.",
                ephemeral=True,
            )
            return

        # ACK the interaction *before* the destructive delete below.
        # ``cleanup_setup_channel_after_completion`` deletes the very
        # channel this view's message lives in.  Once that channel is
        # gone, ``response.edit_message`` 404s (message gone) AND a
        # not-yet-acknowledged ``followup`` 404s with "Unknown Webhook"
        # (10015) — the interaction was never ACKed, so its webhook is
        # invalid.  Deferring ephemerally while the channel + token are
        # still live keeps the followup webhook alive for the
        # confirmation message.  (Regression: clicking "Delete now"
        # crashed with NotFound 404 Unknown Webhook.)
        if not await safe_defer(interaction, ephemeral=True):
            return

        from services import setup_channel as _setup_channel
        from services import setup_session as _setup_session

        try:
            session = await _setup_session.resume_session(guild.id)
        except Exception:
            logger.exception("SetupCompleteView._on_delete: resume failed")
            await interaction.followup.send(
                "I could not read the setup just now. Try again in a moment.",
                ephemeral=True,
            )
            return

        result = await _setup_channel.cleanup_setup_channel_after_completion(
            guild,
            session,
            actor=interaction.user,
        )
        if result.reason != "ok":
            # Channel was NOT deleted (typed guard failure).  The original
            # message + buttons survive; surface the reason ephemerally and
            # leave the buttons clickable so the operator can retry.
            await interaction.followup.send(
                f"⚠️ {result.detail}",
                ephemeral=True,
            )
            return

        # Success — the setup channel (and this view's message) is gone,
        # so there is nothing left to edit.  Confirm via an ephemeral
        # followup and stop the view.
        for child in self.children:
            child.disabled = True  # type: ignore[attr-defined]
        try:
            await interaction.followup.send(
                "✅ Setup channel deleted. `/setup` makes a new one when you need it.",
                ephemeral=True,
            )
        except discord.HTTPException:
            logger.info(
                "SetupCompleteView._on_delete: confirmation followup failed",
            )
        self.stop()

    async def _on_keep(self, interaction: discord.Interaction) -> None:
        if not await _gate_apply(interaction):
            return
        for child in self.children:
            child.disabled = True  # type: ignore[attr-defined]
        await interaction.response.edit_message(view=self)
        await interaction.followup.send(
            "Kept. Use `/setup` any time to change something.",
            ephemeral=True,
        )
        self.stop()


__all__ = [
    "ApplySummary",
    "FinalReviewView",
    "OneByOneView",
    "PartialApplyRecoveryView",
    "SetupCompleteView",
    "_apply_rows_in_order",
    "_sort_ops_for_apply",
    "load_final_review",
]
