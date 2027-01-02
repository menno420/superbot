"""Setup-wizard launcher view + channel-selection helpers.

Hosts the persistent ``SetupLauncherView`` that the launcher cog posts
on ``on_guild_join`` and edits in place on ``on_ready``, plus the
deterministic channel-selection helpers used by ``post_launcher``.

Extracted from :mod:`cogs.setup_cog` to keep the cog file under the
S4.6 800-LOC ceiling and to let the launcher view evolve in views/
alongside the rest of the setup wizard panels.
"""

from __future__ import annotations

import logging

import discord

from core.runtime.interaction_helpers import is_private, safe_defer, safe_followup
from services import setup_access, setup_session
from services.setup_capabilities import Action, assess
from services.setup_session import SetupSession
from views.navigation import attach_back_button
from views.private_panel import defer_private_panel, private_response
from views.setup import controls

logger = logging.getLogger("bot.views.setup.launcher")

_LAUNCHER_TITLE = "🛰 SuperBot setup"
_LAUNCHER_DESC = (
    "Hi! Let's get this server ready. It takes a couple of minutes.\n\n"
    "Press **Start Setup**, choose what you want and skip the rest. Nothing "
    "changes until you apply it. No Administrator permission required.\n\n"
    "-# Come back any time with `/setup`. Looking for something? Try `/help`."
)


def _build_launcher_embed(session: SetupSession | None) -> discord.Embed:
    color = discord.Color.blurple()
    if session is not None and session.setup_status == "complete":
        color = discord.Color.green()
    elif session is not None and session.setup_status == "dismissed":
        color = discord.Color.dark_grey()

    description = _LAUNCHER_DESC
    status = _STATUS_LINES.get(session.setup_status) if session is not None else None
    if status:
        description = f"{_LAUNCHER_DESC}\n\n{status}"

    embed = discord.Embed(
        title=_LAUNCHER_TITLE,
        description=description,
        color=color,
    )
    embed.set_footer(
        text="Only this server's owner and admins can use these buttons.",
    )
    return embed


_STATUS_LINES = {
    "in_progress": "▶ You started setup before. Pick up where you left off.",
    "complete": "✅ Setup is done. You can run it again to change something.",
}

_START_LABELS_BY_STATUS = {
    "pending": "Start Setup",
    "in_progress": "Resume Setup",
    "complete": "Re-run Setup",
    "dismissed": "Start Setup",
}


#: What a posted card shows, and what "More options" opens.
CARD_BUTTONS = frozenset({"setup:start", "setup:more"})
MORE_BUTTONS = frozenset(
    {
        "setup:readiness",
        "setup:smart_suggestions",
        "setup:preset",
        "setup:summary",
        "setup:repost_launcher",
        "setup:dismiss",
    },
)


async def _tools(
    interaction: discord.Interaction,
) -> tuple[discord.Embed, discord.ui.View]:
    view = SetupLauncherView(shown=MORE_BUTTONS)
    if not await view._gate_admin(interaction):
        return discord.Embed(title="Setup access required"), discord.ui.View()
    return discord.Embed(
        title="Optional tools",
        description="You don't need these to get started.\n"
        "`/setup-status` shows what is set up. `/setup-reset` starts over.",
    ), view


async def _open_tool(
    interaction: discord.Interaction, embed: discord.Embed, view: discord.ui.View
) -> None:
    attach_back_button(
        view,
        label="Back to tools",
        custom_id="setup:tools:back",
        parent_builder=_tools,
        private=True,
    )
    await private_response(interaction, embed, view)


# Extends discord.ui.View directly (not BaseView): specialized lifecycle —
# a cross-restart persistent view (timeout=None + static per-button
# custom_id) with per-button owner/admin/apply gating rather than BaseView's
# single invoker lock, and a status-aware label rebind on on_ready.
class SetupLauncherView(discord.ui.View):
    """Persistent owner-gated launcher view.

    ``timeout=None`` + static ``custom_id`` per button = the message
    survives bot restarts; :meth:`SetupCog._resume_launchers` rebinds
    in-flight launcher messages with a status-aware label set on
    ``on_ready``.

    Labels:

    * ``status="pending"`` / ``None`` / ``"dismissed"`` — default
      "Start Setup".
    * ``status="in_progress"`` — "Resume Setup".
    * ``status="complete"`` — "Re-run Setup".

    Custom IDs never change; discord.py routes interactions by id,
    not by label, so the rebound message keeps working against the
    cog-load-registered view.

    ``shown`` picks which buttons a message carries. The join card shows one
    clear choice plus **More options** (:data:`CARD_BUTTONS`); the rest open
    privately from there. The view registered at start-up holds every button,
    so cards posted before this change keep working.
    """

    def __init__(
        self,
        *,
        status: str | None = None,
        shown: frozenset[str] | None = None,
    ) -> None:
        super().__init__(timeout=None)
        self.status = status
        if shown is not None:
            for child in list(self.children):
                if getattr(child, "custom_id", None) not in shown:
                    self.remove_item(child)
        if status is not None:
            self._apply_status_labels(status)

    def _apply_status_labels(self, status: str) -> None:
        start_label = _START_LABELS_BY_STATUS.get(status, "Start Setup")
        for child in self.children:
            if (
                isinstance(child, discord.ui.Button)
                and getattr(child, "custom_id", None) == "setup:start"
            ):
                child.label = start_label

    async def _resolve_session(
        self,
        interaction: discord.Interaction,
    ) -> SetupSession | None:
        if interaction.guild_id is None:
            return None
        return await setup_session.resume_session(interaction.guild_id)

    async def _deny(
        self,
        interaction: discord.Interaction,
        message: str,
    ) -> None:
        await safe_followup(interaction, message, ephemeral=True)

    async def _gate_owner(
        self,
        interaction: discord.Interaction,
    ) -> bool:
        member = interaction.user
        if not isinstance(member, discord.Member):
            await self._deny(
                interaction,
                "This button must be used inside the server.",
            )
            return False
        if not setup_access.is_server_owner(member):
            await self._deny(
                interaction,
                "Only the server owner can start setup or change presets.",
            )
            return False
        return True

    async def _gate_admin(
        self,
        interaction: discord.Interaction,
    ) -> bool:
        member = interaction.user
        if not isinstance(member, discord.Member):
            await self._deny(
                interaction,
                "This button must be used inside the server.",
            )
            return False
        session = await self._resolve_session(interaction)
        if not setup_access.is_setup_admin(member, session):
            await self._deny(
                interaction,
                "Only the server owner, an administrator, or a delegated "
                "setup admin can use this button.",
            )
            return False
        return True

    async def _gate_apply(
        self,
        interaction: discord.Interaction,
    ) -> bool:
        """Gate write-capable actions on the owner-or-delegated ladder.

        Mirrors :func:`services.setup_access.can_apply_setup`, matching the
        wizard / hub / Final Review gates so Smart Suggestions and Choose
        Preset are reachable by delegated setup admins, not just the owner.
        """
        member = interaction.user
        if not isinstance(member, discord.Member):
            await self._deny(
                interaction,
                "This button must be used inside the server.",
            )
            return False
        session = await self._resolve_session(interaction)
        if not setup_access.can_apply_setup(member, session):
            await self._deny(
                interaction,
                "Only the server owner or a delegated setup admin can use "
                "this button. Ask the owner to grant you `/setup-delegate`.",
            )
            return False
        return True

    @discord.ui.button(
        label="Start Setup",
        style=discord.ButtonStyle.success,
        custom_id="setup:start",
    )
    async def _start(
        self,
        interaction: discord.Interaction,
        button: discord.ui.Button,
    ) -> None:
        del button
        guild = interaction.guild
        member = interaction.user
        if guild is None or not isinstance(member, discord.Member):
            await self._deny(interaction, "This can only be used in a server.")
            return

        # The entry checks setup authority on every press, even on an old card.
        from cogs.setup._wizard_entry import open_wizard_from_slash

        await open_wizard_from_slash(interaction)

    @discord.ui.button(
        label="More options",
        style=discord.ButtonStyle.secondary,
        custom_id="setup:more",
    )
    async def _more(
        self,
        interaction: discord.Interaction,
        button: discord.ui.Button,
    ) -> None:
        """The optional tools, privately, so the card keeps one clear choice."""
        del button
        embed, view = await _tools(interaction)
        if not view.children:
            return
        if is_private(interaction.message):
            await private_response(interaction, embed, view)
        else:
            await interaction.response.send_message(
                f"**{embed.title}.** {embed.description}", view=view, ephemeral=True
            )

    @discord.ui.button(
        label="Run Readiness Scan",
        style=discord.ButtonStyle.primary,
        custom_id="setup:readiness",
    )
    async def _readiness(
        self,
        interaction: discord.Interaction,
        button: discord.ui.Button,
    ) -> None:
        del button
        if not await self._gate_admin(interaction):
            return
        guild = interaction.guild
        if guild is None:
            await self._deny(
                interaction,
                "This can only be used in a server.",
            )
            return
        from cogs.diagnostic._platform_embeds import build_setup_readiness_embed

        if not await defer_private_panel(interaction):
            return
        embed = await build_setup_readiness_embed(guild.id, guild=guild)
        await _open_tool(interaction, embed, discord.ui.View())

    @discord.ui.button(
        label="Smart Suggestions",
        style=discord.ButtonStyle.secondary,
        custom_id="setup:smart_suggestions",
    )
    async def _suggestions(
        self,
        interaction: discord.Interaction,
        button: discord.ui.Button,
    ) -> None:
        del button
        if not await self._gate_apply(interaction):
            return
        guild = interaction.guild
        if guild is None or interaction.guild_id is None:
            await self._deny(
                interaction,
                "This can only be used in a server.",
            )
            return

        from services.guild_snapshot import collect as collect_snapshot
        from services.setup_plan import DeterministicAdvisor
        from views.setup.ai_review.main_panel import (
            AIReviewPanelView,
            build_ai_review_embed,
        )

        if not await defer_private_panel(interaction):
            return
        try:
            snapshot = await collect_snapshot(guild)
            # The name rules: nothing about the server leaves the bot here.
            draft = await DeterministicAdvisor().suggest(snapshot)
        except Exception:
            logger.exception("setup launcher: advisor flow failed")
            await self._deny(
                interaction,
                "Smart Suggestions didn't work. **Run Readiness Scan** shows what "
                "is set up now.",
            )
            return

        panel = AIReviewPanelView(interaction.user, draft=draft, snapshot=snapshot)
        await _open_tool(interaction, build_ai_review_embed(draft), panel)
        try:
            await setup_session.mark_in_progress(
                interaction.guild_id,
                step="suggestions",
            )
        except Exception:
            logger.exception("setup launcher: mark_in_progress failed")

    @discord.ui.button(
        label="Automatic post templates",
        style=discord.ButtonStyle.secondary,
        custom_id="setup:preset",
    )
    async def _preset(
        self,
        interaction: discord.Interaction,
        button: discord.ui.Button,
    ) -> None:
        del button
        if not await self._gate_apply(interaction):
            return

        from views.setup.template_picker import TemplatePickerView, build_picker_embed

        picker = TemplatePickerView(interaction.user)
        await _open_tool(interaction, build_picker_embed(), picker)

    @discord.ui.button(
        label="View Summary",
        style=discord.ButtonStyle.secondary,
        custom_id="setup:summary",
        row=1,
    )
    async def _view_summary(
        self,
        interaction: discord.Interaction,
        button: discord.ui.Button,
    ) -> None:
        del button
        if not await self._gate_admin(interaction):
            return
        guild = interaction.guild
        if guild is None or interaction.guild_id is None:
            await self._deny(
                interaction,
                "This can only be used in a server.",
            )
            return
        session = await self._resolve_session(interaction)
        if session is None or session.setup_status != "complete":
            await self._deny(
                interaction,
                "Setup is not complete yet. Run **Start Setup** to finish "
                "the wizard before viewing the summary.",
            )
            return

        from views.setup.summary import (
            SummaryView,
            build_summary_embed,
            build_summary_snapshot,
        )

        if not await defer_private_panel(interaction):
            return
        try:
            snapshot = await build_summary_snapshot(
                session=session,
                guild=guild,
            )
        except Exception:
            logger.exception("setup launcher: summary snapshot build failed")
            await self._deny(
                interaction,
                "I could not make the summary. **Run Readiness Scan** shows what "
                "is set up now.",
            )
            return

        view = SummaryView(
            interaction.user,
            snapshot=snapshot,
            session=session,
        )
        await _open_tool(interaction, build_summary_embed(snapshot), view)

    @discord.ui.button(
        label="Repost launcher",
        style=discord.ButtonStyle.secondary,
        custom_id="setup:repost_launcher",
        row=1,
    )
    async def _repost_launcher(
        self,
        interaction: discord.Interaction,
        button: discord.ui.Button,
    ) -> None:
        del button
        if not await self._gate_admin(interaction):
            return
        guild = interaction.guild
        if guild is None:
            await self._deny(
                interaction,
                "This can only be used in a server.",
            )
            return

        if not await safe_defer(interaction, ephemeral=True, thinking=True):
            return
        channel, message = await post_launcher(guild)
        if message is None:
            await self._deny(
                interaction,
                "Could not post the launcher anywhere — bot has no sendable "
                "channel and the owner has DMs closed.",
            )
            return

        try:
            # The same columns may now point at an active wizard.
            # Reposting a generic card must never displace that anchor.
            session = await self._resolve_session(interaction)
            if session is None or session.setup_channel_id is None:
                await setup_session.start_session(
                    guild_id=guild.id,
                    guild_name=guild.name,
                    owner_id=guild.owner_id or 0,
                    setup_channel_id=channel.id if channel is not None else None,
                    setup_message_id=message.id,
                )
        except Exception:
            logger.exception(
                "setup launcher: start_session refresh failed",
            )

        where = f"<#{channel.id}>" if channel is not None else "the server owner’s DMs"
        await safe_followup(
            interaction,
            f"Launcher reposted in {where}.",
            ephemeral=True,
        )

    @discord.ui.button(
        label="Dismiss",
        style=discord.ButtonStyle.danger,
        custom_id="setup:dismiss",
        row=1,
    )
    async def _dismiss(
        self,
        interaction: discord.Interaction,
        button: discord.ui.Button,
    ) -> None:
        del button
        if not await self._gate_owner(interaction):
            return
        if interaction.guild_id is None:
            await self._deny(
                interaction,
                "This can only be used in a server.",
            )
            return
        await setup_session.dismiss(interaction.guild_id)
        controls.retire(interaction.guild_id)
        await interaction.response.send_message(
            "Setup dismissed. Use the setup launcher later to resume.",
            ephemeral=True,
        )


# ---------------------------------------------------------------------------
# Channel selection — pick the safest place to post the launcher.
# ---------------------------------------------------------------------------


def pick_launcher_channel(guild: discord.Guild) -> discord.TextChannel | None:
    """Return the safest text channel to post the launcher in.

    Order:
      1. ``guild.system_channel`` if the bot can send there.
      2. First channel whose name contains ``admin`` / ``mod`` /
         ``staff`` that the bot can send in.
      3. First channel whose name contains ``bot`` that the bot can
         send in.
      4. First text channel in the guild the bot can send in.
      5. ``None`` — caller should DM the owner instead.
    """
    me = guild.me
    if me is None:
        return None

    system = guild.system_channel
    if (
        isinstance(system, discord.TextChannel)
        and assess(Action.POST, guild, channel=system).available
    ):
        return system

    keyword_groups: tuple[tuple[str, ...], ...] = (
        ("admin", "mod", "staff"),
        ("bot",),
    )
    for needles in keyword_groups:
        for channel in guild.text_channels:
            name = (channel.name or "").lower()
            if (
                any(needle in name for needle in needles)
                and assess(Action.POST, guild, channel=channel).available
            ):
                return channel

    for channel in guild.text_channels:
        if assess(Action.POST, guild, channel=channel).available:
            return channel
    return None


async def post_launcher(
    guild: discord.Guild,
) -> tuple[discord.TextChannel | None, discord.Message | None]:
    """Pick a channel + post the launcher message.

    Returns ``(channel, message)`` on success, ``(None, None)`` when
    no channel is sendable and the owner-DM fallback also failed.
    The caller is responsible for updating ``setup_session`` with the
    resulting ids.
    """
    embed = _build_launcher_embed(None)
    view = SetupLauncherView(shown=CARD_BUTTONS)

    channel = pick_launcher_channel(guild)
    if channel is not None:
        try:
            if assess(Action.EMBED, guild, channel=channel).available:
                message = await channel.send(embed=embed, view=view)
            else:
                message = await channel.send(_LAUNCHER_DESC, view=view)
            return channel, message
        except discord.Forbidden:
            logger.warning(
                "setup launcher: forbidden when posting in #%s (guild=%d)",
                channel.name,
                guild.id,
            )
        except discord.HTTPException as exc:
            logger.warning(
                "setup launcher: HTTP error posting in #%s (guild=%d): %s",
                channel.name,
                guild.id,
                exc,
            )

    # Channel fallback: DM the owner.
    owner = guild.owner
    if owner is not None:
        try:
            # Setup requires guild context. A button in DMs cannot work.
            message = await owner.send(
                f"I couldn't post a setup invitation in **{discord.utils.escape_markdown(guild.name)}**. "
                "Run `/setup` in that server to review access privately. "
                "To post a launcher, I need View Channel and Send Messages in one text channel.",
                allowed_mentions=discord.AllowedMentions.none(),
            )
            logger.info(
                "setup launcher: DMed launcher to owner %d (guild=%d)",
                owner.id,
                guild.id,
            )
            return None, message
        except discord.Forbidden:
            logger.warning(
                "setup launcher: cannot DM owner %d for guild=%d (DMs closed)",
                owner.id,
                guild.id,
            )
        except discord.HTTPException as exc:
            logger.warning(
                "setup launcher: HTTP error DMing owner for guild=%d: %s",
                guild.id,
                exc,
            )

    return None, None


__all__ = [
    "CARD_BUTTONS",
    "MORE_BUTTONS",
    "SetupLauncherView",
    "pick_launcher_channel",
    "post_launcher",
]
