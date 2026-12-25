"""LogChannelSelectView — S7b existing-channel selection for logging bindings.

Ephemeral view that lets an operator pick an existing TextChannel to
bind as ``logging.mod_channel`` or ``logging.cleanup_channel``.  All
writes route through :class:`BindingMutationPipeline` — no direct
binding writes.

The view is launched from the ``!logging set <mod|cleanup>`` typed
command (S7b) and will also be embedded in the logging admin panel
introduced in S7d.

Strict scope (S7b):
- existing-channel selection only; channel creation is S7c.
- bindings only; no scalar settings writes here.
- ephemeral confirmation messages so the operator gets immediate
  feedback without anchoring a panel.
"""

from __future__ import annotations

import logging

import discord

from core.runtime.subsystem_schema import BindingKind

logger = logging.getLogger("bot.cogs.logging.select_view")


# Route tables — kept in sync with ``services.server_logging``'s
# ``_ROUTE_TO_BINDING``. A consistency test pins them together.
_KIND_TO_BINDING: dict[str, str] = {
    "mod": "mod_channel",
    "cleanup": "cleanup_channel",
    # Phase 9a routes — accept the new severity/audit kinds.
    "debug": "debug_channel",
    "info": "info_channel",
    "warning": "warning_channel",
    "error": "error_channel",
    "audit": "audit_channel",
    # Server event logging v1 (Q-0109) — passive-event routes.
    "events": "events_channel",
    "message_log": "message_channel",
    "member_log": "member_channel",
    "role_log": "role_channel",
}

_KIND_TO_LABEL: dict[str, str] = {
    "mod": "moderation log",
    "cleanup": "cleanup log",
    "debug": "debug log",
    "info": "info log",
    "warning": "warning log",
    "error": "error log",
    "audit": "audit log",
    # Server event logging v1 (Q-0109) — passive-event routes. Kept in sync
    # with ``_KIND_TO_BINDING`` (and ``provision_view._KIND_TO_LABEL``) by
    # ``test_logging_routes_panel.test_route_labels_cover_every_kind``. These
    # were missing until the Routes "Set Channel" crash: ``_LogChannelSelect``
    # indexed ``_KIND_TO_LABEL[kind]`` for the placeholder and raised KeyError
    # for every event route, surfacing as the generic view-error ephemeral.
    "events": "server event log",
    "message_log": "message event log",
    "member_log": "member event log",
    "role_log": "role event log",
}


def _binding_name_for(kind: str) -> str:
    binding_name = _KIND_TO_BINDING.get(kind)
    if binding_name is None:
        raise ValueError(f"unknown logging channel kind: {kind!r}")
    return binding_name


def _label_for(kind: str) -> str:
    """Human label for *kind* — **total**, never raises.

    Falls back to a derived ``"<kind> log"`` for any route not explicitly
    named, so a future route added to ``_KIND_TO_BINDING`` can never crash the
    channel picker the way the Q-0109 event routes did (added to the binding
    map but not this label map → KeyError at the ``_LogChannelSelect``
    placeholder). The pin test still requires an explicit, nicer label for
    every known kind — this is the defence-in-depth backstop, not a licence to
    skip the map.
    """
    return _KIND_TO_LABEL.get(kind, f"{kind.replace('_', ' ')} log")


class _LogChannelSelect(discord.ui.ChannelSelect):  # type: ignore[type-arg]
    """Channel picker constrained to TextChannels in the current guild."""

    def __init__(self, kind: str) -> None:
        # Validate up front so a bad caller sees ValueError rather
        # than a confusing KeyError from the label lookup below.
        _binding_name_for(kind)
        self.kind = kind
        super().__init__(
            placeholder=f"Pick the {_label_for(kind)} channel…",
            min_values=1,
            max_values=1,
            channel_types=[discord.ChannelType.text],
            row=0,
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        await _commit_selection(
            interaction,
            kind=self.kind,
            target=self.values[0],
        )


class _ClearBindingButton(discord.ui.Button):
    """Clear the current binding (sets target to NULL)."""

    def __init__(self, kind: str) -> None:
        self.kind = kind
        super().__init__(
            label="Clear channel",
            style=discord.ButtonStyle.secondary,
            row=1,
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        await _commit_clear(interaction, kind=self.kind)


# Extends discord.ui.View directly (not BaseView): specialized lifecycle —
# a single-shot ephemeral select flow that self-stops after a successful
# interaction and edits no parent message; the ephemeral message is
# auto-dismissed by Discord, so BaseView's on_timeout edit has no target.
class LogChannelSelectView(discord.ui.View):
    """Invoker-locked view with one ChannelSelect + a Clear button.

    The view does not edit a parent message; selection callbacks send
    ephemeral confirmation messages.  The view itself self-stops after
    a successful interaction.
    """

    def __init__(
        self,
        author: discord.Member | discord.User,
        kind: str,
    ) -> None:
        super().__init__(timeout=120)
        self._author = author
        self.kind = kind
        self.add_item(_LogChannelSelect(kind))
        self.add_item(_ClearBindingButton(kind))

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self._author.id:
            await interaction.response.send_message(
                "This selector isn't yours.",
                ephemeral=True,
            )
            return False
        return True


# ---------------------------------------------------------------------------
# Commit helpers — both go through BindingMutationPipeline
# ---------------------------------------------------------------------------


async def _saved_text(guild: discord.Guild, kind: str, mention: str) -> str:
    """Where the log goes now, and that logging itself may still be off."""
    from services.server_logging import is_enabled

    text = f"The {_label_for(kind)} goes to {mention}."
    try:
        on = await is_enabled(guild.id)
    except Exception:  # noqa: BLE001 — the channel is saved; only the hint is lost
        logger.debug("could not read whether logging is on", exc_info=True)
        return text
    if not on:
        text += (
            "\n⚠️ Logging is still **off**. Press **⚙️ Change settings** in "
            "`!logging` to turn it on."
        )
    return text


def _cleared_text(kind: str) -> str:
    """What happens to a log that has no channel of its own any more."""
    from services.server_logging import _ROUTE_FALLBACK

    parent = _ROUTE_FALLBACK.get(kind)
    if parent is None:
        return f"The {_label_for(kind)} stops until you pick a new channel."
    return f"From now on it goes to the {_label_for(parent)}, if that has a channel."


async def _commit_selection(
    interaction: discord.Interaction,
    *,
    kind: str,
    target: (
        discord.abc.GuildChannel
        | discord.app_commands.AppCommandChannel
        | discord.app_commands.AppCommandThread
    ),
) -> None:
    """Write the binding via :class:`BindingMutationPipeline`.

    ``target`` accepts the interaction-time channel forms produced by
    :class:`discord.ui.ChannelSelect` (``AppCommandChannel`` /
    ``AppCommandThread``) as well as resolved guild channels — only
    ``.id`` and ``.mention`` are used.

    Always responds ephemerally with success/failure.  Caller-facing
    errors carry the exception class name; the full traceback is
    logged.
    """
    guild = interaction.guild
    if guild is None:
        await interaction.response.send_message(
            "This only works in a server.",
            ephemeral=True,
        )
        return

    binding_name = _binding_name_for(kind)
    actor = interaction.user
    if not isinstance(actor, discord.Member):
        await interaction.response.send_message(
            "I could not check who you are in this server. Please try again.",
            ephemeral=True,
        )
        return

    from services.binding_mutation import (
        BindingMutationError,
        BindingMutationPipeline,
    )
    from services.server_logging import log_staff_roles
    from services.setup_capabilities import Action, assess

    staff = await log_staff_roles(guild)
    channel = guild.get_channel(target.id)
    check = assess(Action.PRIVATE_LOG, guild, channel=channel, staff_roles=staff)
    if not isinstance(channel, discord.TextChannel) or not check.available:
        reason = (
            check.reason
            if isinstance(channel, discord.TextChannel)
            else "Choose a text channel in this server."
        )
        missing = ", ".join(p.replace("_", " ").title() for p in check.missing)
        await interaction.response.send_message(
            (f"Missing {missing}. " if missing else "")
            + reason
            + " The saved destination is unchanged.",
            ephemeral=True,
        )
        return

    try:
        await BindingMutationPipeline().set_binding(
            guild=guild,
            subsystem="logging",
            binding_name=binding_name,
            kind=BindingKind.CHANNEL,
            target_id=target.id,
            actor=actor,
        )
    except BindingMutationError as exc:
        logger.warning(
            "logging.%s bind failed (guild=%d, target=%d, actor=%d): %s",
            binding_name,
            guild.id,
            target.id,
            actor.id,
            exc,
        )
        await interaction.response.send_message(
            f"❌ I could not save the channel for the {_label_for(kind)}. "
            "Nothing changed; please try again.",
            ephemeral=True,
        )
        return

    embed = discord.Embed(
        title=f"✅ {_label_for(kind).capitalize()} channel saved",
        description=await _saved_text(guild, kind, target.mention),
        color=discord.Color.green(),
    )
    await interaction.response.send_message(embed=embed, ephemeral=True)


async def _commit_clear(
    interaction: discord.Interaction,
    *,
    kind: str,
) -> None:
    """Clear the binding via :class:`BindingMutationPipeline`."""
    guild = interaction.guild
    if guild is None:
        await interaction.response.send_message(
            "This only works in a server.",
            ephemeral=True,
        )
        return

    binding_name = _binding_name_for(kind)
    actor = interaction.user
    if not isinstance(actor, discord.Member):
        await interaction.response.send_message(
            "I could not check who you are in this server. Please try again.",
            ephemeral=True,
        )
        return

    from services.binding_mutation import (
        BindingMutationError,
        BindingMutationPipeline,
    )

    try:
        await BindingMutationPipeline().clear_binding(
            guild=guild,
            subsystem="logging",
            binding_name=binding_name,
            kind=BindingKind.CHANNEL,
            actor=actor,
        )
    except BindingMutationError as exc:
        logger.warning(
            "logging.%s clear failed (guild=%d, actor=%d): %s",
            binding_name,
            guild.id,
            actor.id,
            exc,
        )
        await interaction.response.send_message(
            f"❌ I could not clear the channel for the {_label_for(kind)}. "
            "Nothing changed; please try again.",
            ephemeral=True,
        )
        return

    embed = discord.Embed(
        title=f"✅ {_label_for(kind).capitalize()} channel cleared",
        description=_cleared_text(kind),
        color=discord.Color.green(),
    )
    await interaction.response.send_message(embed=embed, ephemeral=True)


__all__ = ["LogChannelSelectView"]
