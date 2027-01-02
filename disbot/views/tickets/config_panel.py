"""Ticket configuration panel — fully button/dropdown driven, no typing.

The single interactive surface for standing tickets up: pick a **staff role**
and **transcript log** from native dropdowns (so a role/channel name can never
be mistyped), one-click **auto-create** the log channel if you don't have one,
**Enable**, and **post the open-ticket panel** — all without a command argument.

Reused by two consumers: the `!setup` wizard's Support Tickets section
(`views/setup/sections/ticket.py`) and the `!ticketsetup` command
(`cogs/ticket_cog.py`). It lives in the ticket domain (`views/tickets/`) rather
than the setup wizard so both can depend on it without the ticket domain
depending on the wizard. All writes go through the audited
`services.ticket_mutation` seam (the direct lane — focused / reversible /
single-domain); ticket config lives in its own table, not the `set_setting`
pipeline, so nothing here stages a draft op.
"""

from __future__ import annotations

import logging

import discord

from core.runtime import guild_resources as resources
from core.runtime.interaction_helpers import safe_defer, safe_followup
from core.runtime.permission_checks import member_has_perms_or_owner
from services import ticket_mutation, ticket_service
from utils.channel_privacy import public_transcript_warning
from views.base import BaseView

logger = logging.getLogger("bot.views.tickets.config_panel")


def _save_label(enabled: bool) -> str:
    """The save button's name: picks only take effect once it is pressed."""
    return "Save changes" if enabled else "Enable tickets"


def build_ticket_config_embed(
    *,
    enabled: bool = False,
    staff_role_id: int | None = None,
    log_channel_id: int | None = None,
    max_open_per_user: int | None = None,
    guild: discord.Guild | None = None,
    log_cleared: bool = False,
    wizard: bool = False,
    create_log: bool = False,
) -> discord.Embed:
    """Render the config panel, reflecting any pending / current state."""
    embed = discord.Embed(
        title="🎫 Support Tickets",
        description=(
            "Let members open **private support tickets** — a per-member channel "
            "only they and your staff can see. They open one with `!ticket new`, "
            "a button panel, or by asking the AI.\n\n"
            "**1.** Pick a **staff role** below (required).\n"
            "**2.** Pick a private **transcript log** channel, tap **Auto-create** to "
            "make one, or tap **No transcript log**.\n"
            f"**3.** Tap **{_save_label(enabled)}** — then **Post panel** so "
            "members get a button.\n\n"
            "_Ticket channels are created automatically under a “Tickets” category "
            "when a member opens one — nothing to set up there._"
        ),
        color=discord.Color.blurple(),
    )
    role_text = "_(not set — required)_"
    if staff_role_id:
        role = (
            resources.resolve_role(guild, role_id=staff_role_id)
            if guild is not None
            else None
        )
        role_text = role.mention if role is not None else f"`{staff_role_id}`"
    log_text = (
        "**none** — transcripts are not saved to a channel"
        if log_cleared
        else "_(none — tap Auto-create or pick one)_"
    )
    if wizard and not log_cleared:
        log_text = (
            "New private #ticket-transcripts on Apply"
            if create_log
            else "None selected"
        )
    warning = None
    if log_channel_id:
        log = guild.get_channel(log_channel_id) if guild is not None else None
        log_text = (
            log.mention
            if isinstance(log, discord.TextChannel)
            else f"`{log_channel_id}`"
        )
        warning = public_transcript_warning(log)
    embed.add_field(
        name="Selected" if wizard or not enabled else "Current",
        value=(
            f"• Status: **{'enabled' if enabled else 'not enabled yet'}**\n"
            f"• Staff role: {role_text}\n"
            f"• Transcript log: {log_text}\n"
            f"• Max open per user: **{max_open_per_user or 3}**"
        ),
        inline=False,
    )
    if warning:
        embed.add_field(name="Transcript log is public", value=warning, inline=False)
    embed.set_footer(
        text="Tune limits / blacklist later with !ticketlimit and !ticketblacklist.",
    )
    return embed


class _StaffRoleSelect(discord.ui.RoleSelect):
    """Pick the staff role that can see + manage every ticket."""

    def __init__(self) -> None:
        super().__init__(
            placeholder="Staff role (required) — who handles tickets…",
            min_values=1,
            max_values=1,
            row=0,
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        view: TicketConfigPanelView = self.view  # type: ignore[assignment]
        view.staff_role_id = self.values[0].id
        await interaction.response.edit_message(embed=view.render(), view=view)


class _LogChannelSelect(discord.ui.ChannelSelect):
    """Pick the optional channel that closed-ticket transcripts post to."""

    def __init__(self) -> None:
        super().__init__(
            placeholder="Transcript log channel (optional)…",
            channel_types=[discord.ChannelType.text],
            min_values=1,
            max_values=1,
            row=1,
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        view: TicketConfigPanelView = self.view  # type: ignore[assignment]
        view.log_channel_id = self.values[0].id
        view.log_cleared = False
        view.create_log = False
        await interaction.response.edit_message(embed=view.render(), view=view)


class _TicketManagerView(BaseView):
    """The original manager must still have access in the same guild."""

    _guild: discord.Guild | None

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if not await super().interaction_check(interaction):
            return False
        if (
            self._guild is not None
            and interaction.guild is not None
            and interaction.guild.id == self._guild.id
            and member_has_perms_or_owner(interaction.user, manage_guild=True)
        ):
            return True
        await interaction.response.send_message(
            "You need Manage Server here to configure tickets.",
            ephemeral=True,
        )
        return False


class _LauncherChannelSelect(discord.ui.ChannelSelect):
    def __init__(self) -> None:
        super().__init__(
            placeholder="Pick a channel your members can see…",
            channel_types=[discord.ChannelType.text],
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        from views.tickets import post_launcher

        guild = interaction.guild
        channel = guild.get_channel(self.values[0].id) if guild else None
        if not await safe_defer(interaction):
            return
        if not isinstance(channel, discord.TextChannel):
            await safe_followup(
                interaction, "I can't see that channel.", ephemeral=True
            )
            return
        try:
            await post_launcher(channel)
        except discord.HTTPException:
            await safe_followup(
                interaction,
                f"I can't post in {channel.mention}. Let me send messages there, "
                "then pick it again.",
                ephemeral=True,
            )
            return
        await safe_followup(
            interaction,
            f"📮 Members can now press **Open a ticket** in {channel.mention}.",
            ephemeral=True,
        )


class _LauncherChannelView(_TicketManagerView):
    STANDARD_NAV = False

    def __init__(
        self, author: discord.Member | discord.User, *, guild: discord.Guild
    ) -> None:
        super().__init__(author)
        self._guild = guild
        self.add_item(_LauncherChannelSelect())


class TicketConfigLauncher(_TicketManagerView):
    """Public prefix commands expose only this button, never stored settings."""

    STANDARD_NAV = False

    def __init__(
        self, author: discord.Member | discord.User, *, guild: discord.Guild
    ) -> None:
        super().__init__(author)
        self._guild = guild

    @discord.ui.button(label="Open ticket settings", style=discord.ButtonStyle.primary)
    async def open_settings(
        self,
        interaction: discord.Interaction,
        button: discord.ui.Button,  # type: ignore[type-arg]
    ) -> None:
        if interaction.guild is None:
            return
        # Acknowledge privately before reading settings. An edit of the button's
        # source message would expose the settings on the public launcher.
        if not await safe_defer(interaction, ephemeral=True, thinking=True):
            return
        embed, view = await open_ticket_config_panel(
            interaction.user, guild=interaction.guild
        )
        view.message = await safe_followup(
            interaction, embed=embed, view=view, ephemeral=True
        )


class TicketConfigPanelView(_TicketManagerView):
    """Dropdowns + Auto-create + Enable + Post-panel — the no-typing setup UI."""

    # A transient config flow, not a navigable hub panel.
    STANDARD_NAV = False

    def __init__(
        self,
        author: discord.Member | discord.User,
        *,
        guild: discord.Guild | None = None,
        enabled: bool = False,
        staff_role_id: int | None = None,
        log_channel_id: int | None = None,
        max_open_per_user: int | None = None,
        timeout: int = 300,
    ) -> None:
        super().__init__(author, public=False, timeout=timeout)
        self._guild = guild
        self._enabled = enabled
        self.staff_role_id = staff_role_id
        self.log_channel_id = log_channel_id
        # Only an explicit "No transcript log" clears the stored channel, so a
        # panel that failed to load the config can't wipe it by saving.
        self.log_cleared = False
        self.wizard = False
        self.create_log = False
        self._max_open_per_user = max_open_per_user
        self.enable.label = _save_label(enabled)
        self.add_item(_StaffRoleSelect())
        self.add_item(_LogChannelSelect())

    def render(self) -> discord.Embed:
        embed = build_ticket_config_embed(
            enabled=self._enabled,
            staff_role_id=self.staff_role_id,
            log_channel_id=self.log_channel_id,
            max_open_per_user=self._max_open_per_user,
            guild=self._guild,
            log_cleared=self.log_cleared,
            wizard=self.wizard,
            create_log=self.create_log,
        )
        if self.wizard:
            embed.description = (
                "Pick the role that answers private tickets. Choose a private transcript channel, "
                "ask me to create one or choose no log. Press **Prepare tickets**, then **Back to step**."
            )
            embed.set_footer(
                text="After Apply, use !ticketsetup to post the button where members can see it."
            )
        return embed

    @discord.ui.button(
        label="Auto-create log channel",
        emoji="🪄",
        style=discord.ButtonStyle.secondary,
        row=2,
    )
    async def autocreate_log(
        self,
        interaction: discord.Interaction,
        button: discord.ui.Button,  # type: ignore[type-arg]
    ) -> None:
        guild = interaction.guild
        if guild is None:
            await interaction.response.send_message(
                "Tickets can only be configured inside a server.",
                ephemeral=True,
            )
            return
        if self.wizard:
            self.create_log = True
            self.log_channel_id = None
            self.log_cleared = False
            await interaction.response.edit_message(embed=self.render(), view=self)
            return
        result = await ticket_mutation.create_log_channel(
            guild,
            interaction.user.id,
            staff_role_id=self.staff_role_id,
        )
        if not result.success:
            await interaction.response.send_message(result.message, ephemeral=True)
            return
        self.log_channel_id = result.channel_id
        self.log_cleared = False
        await interaction.response.edit_message(embed=self.render(), view=self)
        await interaction.followup.send(result.message, ephemeral=True)

    @discord.ui.button(
        label="No transcript log",
        emoji="🚫",
        style=discord.ButtonStyle.secondary,
        row=2,
    )
    async def no_log(
        self,
        interaction: discord.Interaction,
        button: discord.ui.Button,  # type: ignore[type-arg]
    ) -> None:
        """Choose "none"; like the pickers, it takes effect once saved."""
        self.log_channel_id = None
        self.log_cleared = True
        self.create_log = False
        await interaction.response.edit_message(embed=self.render(), view=self)

    @discord.ui.button(
        label="Enable tickets",
        emoji="✅",
        style=discord.ButtonStyle.success,
        row=2,
    )
    async def enable(
        self,
        interaction: discord.Interaction,
        button: discord.ui.Button,  # type: ignore[type-arg]
    ) -> None:
        guild = interaction.guild
        if guild is None:
            await interaction.response.send_message(
                "Tickets can only be configured inside a server.",
                ephemeral=True,
            )
            return
        if self.staff_role_id is None:
            await interaction.response.send_message(
                "Pick a **staff role** first — it's who can see and handle tickets.",
                ephemeral=True,
            )
            return
        issue = ticket_service.setup_issue(
            guild, self.staff_role_id, self.log_channel_id
        )
        if issue:
            await interaction.response.send_message(issue, ephemeral=True)
            return
        if self.wizard:
            import json

            from services.setup_choices import TICKET
            from views.setup.sections.basics import _may_change, _prepare

            if await _may_change(interaction):
                await _prepare(
                    interaction,
                    "ticket",
                    [
                        (
                            *TICKET,
                            json.dumps(
                                [
                                    self.staff_role_id,
                                    self.log_channel_id,
                                    self.create_log,
                                ]
                            ),
                        )
                    ],
                )
            return
        await ticket_mutation.update_config(
            guild.id,
            interaction.user.id,
            enabled=True,
            staff_role_id=self.staff_role_id,
            log_channel_id=self.log_channel_id,
            clear_log_channel=self.log_cleared,
        )
        self._enabled = True
        self.enable.label = _save_label(True)
        embed = self.render()
        embed.color = discord.Color.green()
        embed.set_footer(
            text="Tickets are live. Tap Post panel so members can open one.",
        )
        await interaction.response.edit_message(embed=embed, view=self)

    @discord.ui.button(
        label="Post open-ticket panel here",
        emoji="📋",
        style=discord.ButtonStyle.secondary,
        row=3,
    )
    async def post_panel(
        self,
        interaction: discord.Interaction,
        button: discord.ui.Button,  # type: ignore[type-arg]
    ) -> None:
        if self.wizard or not self._enabled:
            await interaction.response.send_message(
                "Enable tickets first, then post the panel.",
                ephemeral=True,
            )
            return
        channel = interaction.channel
        if not isinstance(channel, discord.TextChannel):
            await interaction.response.send_message(
                "Run this in a normal text channel to post the panel.",
                ephemeral=True,
            )
            return
        # In the private setup channel members would never see the button.
        if not channel.permissions_for(channel.guild.default_role).view_channel:
            await interaction.response.send_message(
                "Members can't see this channel. Where should the ticket button go?",
                view=_LauncherChannelView(interaction.user, guild=channel.guild),
                ephemeral=True,
            )
            return
        from views.tickets import post_launcher

        try:
            await post_launcher(channel)
        except discord.Forbidden:
            await interaction.response.send_message(
                "I need permission to send messages in this channel.",
                ephemeral=True,
            )
            return
        # Reflect the result in the config panel itself (edit in place).
        embed = self.render()
        embed.color = discord.Color.green()
        embed.set_footer(text=f"📮 Open-ticket panel posted in #{channel.name}.")
        await interaction.response.edit_message(embed=embed, view=self)


async def open_ticket_config_panel(
    interaction_or_ctx_author: discord.Member | discord.User,
    *,
    guild: discord.Guild,
    wizard: bool = False,
) -> tuple[discord.Embed, TicketConfigPanelView]:
    """Build the embed + view seeded from the guild's current ticket config.

    Returns ``(embed, view)`` for the caller to send (ephemeral from the wizard
    or the ``!ticketsetup`` launcher). Best-effort config read.
    """
    cfg = None
    try:
        cfg = await ticket_service.get_config(guild.id)
    except Exception:  # pragma: no cover — read is informational
        if wizard:
            raise
        logger.exception("ticket config panel: get_config failed (guild=%d)", guild.id)
    view = TicketConfigPanelView(
        interaction_or_ctx_author,
        guild=guild,
        enabled=bool(cfg and cfg.enabled),
        staff_role_id=cfg.staff_role_id if cfg else None,
        log_channel_id=cfg.log_channel_id if cfg else None,
        max_open_per_user=cfg.max_open_per_user if cfg else None,
    )
    if wizard:
        view.wizard = True
        view.remove_item(view.post_panel)
        view.enable.label = "Prepare tickets"
        view.autocreate_log.label = "Create private log on Apply"
    return view.render(), view


__all__ = [
    "TicketConfigLauncher",
    "TicketConfigPanelView",
    "build_ticket_config_embed",
    "open_ticket_config_panel",
]
