"""Private, author-bound entry to Essential Setup. Only explicit buttons begin work."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

import discord

from core.runtime import usage
from core.runtime.interaction_helpers import safe_defer, safe_edit, safe_followup
from services import setup_access, setup_channel, setup_session
from services.setup_capabilities import Action, assess, can_clean_up_anywhere
from services.setup_permission_guide import PERMISSIONS
from services.setup_review import DEFAULTS, FEATURES, Review, review
from views.base import BaseView

if TYPE_CHECKING:
    from services.setup_session import SetupSession

_DENIED = (
    "Only the server owner or an authorized setup admin can use this private review."
)
_UNAVAILABLE = (
    "I couldn't check your saved setup. Nothing was changed. Try /setup again."
)
_READ_ONLY = (
    "Read-only review. Only the owner or a delegated setup admin can save changes."
)


def _never_finished(session: SetupSession | None) -> bool:
    return session is None or session.setup_status != "complete"


async def open_access(interaction: discord.Interaction, bot: Any) -> None:
    """Respond privately, even to a click on a persistent public launcher."""
    if not await safe_defer(interaction, ephemeral=True, thinking=True):
        return
    guild, member = interaction.guild, interaction.user
    if (
        guild is None
        or not isinstance(member, discord.Member)
        or member.guild.id != guild.id
    ):
        await safe_followup(interaction, _DENIED, ephemeral=True)
        return
    try:
        session = await setup_session.resume_session(guild.id)
    except Exception:  # noqa: BLE001 - do not reset a session when storage is down
        await safe_followup(interaction, _UNAVAILABLE, ephemeral=True)
        return
    if not setup_access.can_view_setup(member, session):
        await safe_followup(interaction, _DENIED, ephemeral=True)
        return
    report = await review(guild, interaction.channel, bot, DEFAULTS, session=session)
    view = AccessView(member, session, report, DEFAULTS)
    await safe_followup(interaction, view.text(), view=view, ephemeral=True)


class _Choice(discord.ui.Select):  # type: ignore[type-arg]
    def __init__(self, selected: frozenset[str], guide: bool) -> None:
        self.guide = guide
        if guide:
            options = [
                discord.SelectOption(label=p.name, value=k)
                for k, p in PERMISSIONS.items()
            ]
        else:
            options = [
                discord.SelectOption(label=v, value=k, default=k in selected)
                for k, v in FEATURES.items()
            ]
        super().__init__(
            placeholder="Explain a permission" if guide else "Select features to check",
            options=options,
            min_values=1,
            max_values=1 if guide else len(options),
            row=0,
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        if not isinstance(self.view, AccessView):
            return
        await self.view.handle(
            interaction, "explain" if self.guide else "choose", self.values
        )


class _Button(discord.ui.Button):  # type: ignore[type-arg]
    def __init__(
        self, label: str, action: str, row: int, *, primary: bool = False
    ) -> None:
        self.action = action
        super().__init__(
            label=label,
            row=row,
            style=discord.ButtonStyle.primary
            if primary
            else discord.ButtonStyle.secondary,
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        if not isinstance(self.view, AccessView):
            return
        await self.view.handle(interaction, self.action)


class AccessView(BaseView):
    def __init__(
        self,
        member: discord.Member,
        session: SetupSession | None,
        report: Review,
        selected: frozenset[str],
        guide: str | None = None,
    ) -> None:
        super().__init__(member, public=False, timeout=600)
        self.used = False
        self.member = member
        self.selected = selected
        self.report = report
        self.guide = guide
        self.writable = setup_access.can_apply_setup(member, session)
        self.first_setup = _never_finished(session)
        self.add_item(_Choice(selected, guide is not None))
        if guide is not None:
            self.add_item(_Button("Back", "home", 1))
        else:
            self.add_item(_Button("Use as is", "close", 1))
            self.add_item(_Button("Review permissions", "guide", 1))
            self.add_item(_Button("Recheck access", "refresh", 1))
            self.add_item(_Button("Check my setup", "health", 3))
            if self.writable:
                # The default ticks open one question. A server that never
                # finished setup needs all of them, so those come first there.
                first = self.first_setup
                buttons = [
                    _Button("Set up privately", "continue", 2, primary=not first),
                    _Button("Use existing only", "manual", 2),
                ]
                buttons.insert(
                    0 if first else 2, _Button("All steps", "all", 2, primary=first)
                )
                for button in buttons:
                    self.add_item(button)
                if session and session.essential_step is not None:
                    self.add_item(_Button("Resume setup", "resume", 3))
                if "workspace" in selected and (
                    assess(Action.WORKSPACE, member.guild).available
                    or (
                        session
                        and session.setup_channel_id
                        and setup_channel.workspace_is_private(
                            member.guild,
                            member.guild.get_channel(session.setup_channel_id),
                            session,
                        )
                    )
                ):
                    self.add_item(
                        _Button("Create or reuse #superbot-setup", "workspace", 3)
                    )
        self.add_item(_Button("Cancel", "cancel", 4))

    def text(self) -> str:
        if self.guide is not None:
            entry = PERMISSIONS[self.guide]
            return f"**{entry.name}**\n{entry.explain()}\n\nThis guide grants nothing. Choose another permission or go back."
        note = (
            "Select features below to check access. **Use as is** keeps your settings. "
            "**Set up privately** opens matching steps. Each Save applies that step. "
            "**Use existing only** skips automatic creation."
            if self.writable
            else _READ_ONLY
        )
        if self.first_setup and self.writable:
            starter = (
                "Start by choosing what kind of server you run. Spam cleanup only "
                "works where SuperBot can manage messages."
                if can_clean_up_anywhere(self.member.guild)
                else "You can continue without starter sets or spam cleanup. To include "
                "them, allow Manage Messages for SuperBot in a text channel it can "
                "read and write in, then press **Recheck access**."
            )
            note = f"New here? **All steps** walks through the available sections. {starter}\n{note}"
        if "workspace" in self.selected and self.writable:
            note += " The separate workspace button posts setup for the owner, admins and delegates."
        if any(
            isinstance(item, _Button) and item.action == "resume"
            for item in self.children
        ):
            note += " Resume continues from the saved step without automatic creation. Starting again replaces that position."
        return self.report.summary(limit=1998 - len(note)) + "\n\n" + note

    async def handle(
        self,
        interaction: discord.Interaction,
        action: str,
        values: list[str] | None = None,
    ) -> None:
        # Random discord.py component IDs have no registered router owner.
        with usage.direct(interaction, f"setup.{action}") as observation:
            if self.used:
                observation.outcome = "duplicate"
                await safe_followup(
                    interaction,
                    "This review has already been used. Reopen /setup.",
                    ephemeral=True,
                )
                return
            if not await safe_defer(interaction):
                observation.outcome = "unavailable"
                return
            member, guild = interaction.user, interaction.guild
            if (
                not isinstance(member, discord.Member)
                or guild is None
                or member.id != self.member.id
                or member.guild.id != guild.id
                or guild.id != self.member.guild.id
            ):
                observation.outcome = "denied"
                await safe_followup(interaction, _DENIED, ephemeral=True)
                return
            try:
                session = await setup_session.resume_session(guild.id)
            except Exception:  # noqa: BLE001
                observation.outcome = "unavailable"
                await safe_followup(interaction, _UNAVAILABLE, ephemeral=True)
                return
            if not setup_access.can_view_setup(member, session):
                observation.outcome = "denied"
                await safe_followup(interaction, _DENIED, ephemeral=True)
                return
            if action == "health":
                from views.setup.essential_setup import build_check_setup_embed

                if not setup_access.can_run_readiness(member, session):
                    observation.outcome = "denied"
                    await safe_followup(interaction, _DENIED, ephemeral=True)
                    return
                embed = await build_check_setup_embed(guild, member)
                await safe_followup(interaction, embed=embed, ephemeral=True)
                return
            if action in ("close", "cancel"):
                await interaction.edit_original_response(
                    content="Nothing changed. Return with /setup any time.", view=None
                )
                return
            if action in ("continue", "manual", "resume", "workspace", "all"):
                if not setup_access.can_apply_setup(member, session):
                    observation.outcome = "denied"
                    await safe_followup(interaction, _READ_ONLY, ephemeral=True)
                    return
                if self.used:
                    observation.outcome = "duplicate"
                    return
                self.used = True
                try:
                    await self._begin(
                        interaction, guild, member, session, action, observation
                    )
                except Exception:
                    self.used = False
                    raise
                self.used = observation.outcome == "ok"
                return
            selected = self.selected
            guide = None
            if action == "choose" and values:
                selected = frozenset(values) & FEATURES.keys()
            if action == "guide":
                guide = next(iter(self.report.missing), "view_channel")
            if action == "explain" and values and values[0] in PERMISSIONS:
                guide = values[0]
            report = (
                self.report
                if guide
                else await review(
                    guild,
                    interaction.channel,
                    interaction.client,
                    frozenset(selected),
                    session=session,
                )
            )
            if report.missing and guide is None:
                observation.outcome = "degraded"
            view = AccessView(member, session, report, frozenset(selected), guide)
            if not await safe_edit(interaction, content=view.text(), view=view):
                observation.outcome = "unavailable"

    async def _begin(
        self,
        interaction: discord.Interaction,
        guild: discord.Guild,
        member: discord.Member,
        session: SetupSession | None,
        action: str,
        observation: usage.Observation,
    ) -> None:
        from views.setup.essential_setup import (
            EssentialFlow,
            open_essential_setup_in_setup_channel,
        )

        if action == "resume" and (session is None or session.essential_step is None):
            observation.outcome = "blocked"
            await safe_followup(
                interaction, "No active step. Reopen /setup.", ephemeral=True
            )
            return
        if session is None:
            try:
                session = await setup_session.start_session(
                    guild_id=guild.id, guild_name=guild.name, owner_id=guild.owner_id
                )
            except Exception:  # noqa: BLE001
                observation.outcome = "unavailable"
                await safe_followup(interaction, _UNAVAILABLE, ephemeral=True)
                return
        if action == "workspace":
            channel, message, reason = await open_essential_setup_in_setup_channel(
                guild, member
            )
            if reason == "ok" and message is not None and channel is not None:
                await interaction.edit_original_response(
                    content=f"[Open private setup]({message.jump_url})", view=None
                )
                return
            observation.outcome = "blocked"
            await safe_followup(
                interaction,
                "The workspace is unavailable. Use **Set up privately** here or check access again.",
                ephemeral=True,
            )
            return
        flow = EssentialFlow(member, guild)
        if action == "resume":
            flow.restore(session)
        else:
            flow.configure(
                frozenset() if action == "all" else self.selected,
                manual=action == "manual",
                resume=None,
                first_setup=action == "continue" and _never_finished(session),
            )
        if flow.done:
            observation.outcome = "blocked"
            reason = " ".join(flow.unavailable) or "No matching steps."
            await safe_followup(
                interaction,
                f"{reason} Choose another feature or check access again. Your saved progress is unchanged.",
                ephemeral=True,
            )
            return
        view = await flow.prepared_view()
        if await safe_edit(interaction, content="", embed=view.render(), view=view):  # type: ignore[attr-defined]
            await flow.persist_progress()
        else:
            observation.outcome = "unavailable"
