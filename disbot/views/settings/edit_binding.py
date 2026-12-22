"""BindingSelectView — edit a subsystem's channel / role / category binding.

The Settings subsystem page used to *list* declared bindings (log
channels, the level-up channel, the economy log, …) without any way to
change them, so an admin had to know each feature's own command. This
widget closes that gap: picking a binding in the page's "Change a channel
or role…" select replies with an ephemeral native picker of the right kind
plus a **Clear** button.

Every write goes through
:class:`services.binding_mutation.BindingMutationPipeline` — the one
canonical binding writer, which re-checks the actor's authority
(``BindingSpec.capability_required``) and writes the audit row.
"""

from __future__ import annotations

import logging

import discord

from core.runtime.subsystem_schema import BindingKind, BindingSpec
from views.base import BaseView

logger = logging.getLogger("bot.views.settings.edit_binding")

# Binding kinds this widget can edit. THREAD has no native picker that a
# server admin would recognise, so it is left to its feature's own panel.
EDITABLE_BINDING_KINDS: frozenset[BindingKind] = frozenset(
    {BindingKind.CHANNEL, BindingKind.ROLE, BindingKind.CATEGORY, BindingKind.MEMBER},
)

_CHANNEL_TYPES: dict[BindingKind, list[discord.ChannelType]] = {
    BindingKind.CHANNEL: [discord.ChannelType.text, discord.ChannelType.news],
    BindingKind.CATEGORY: [discord.ChannelType.category],
}


def humanize(name: str) -> str:
    """``announce_channel`` → ``Announce channel`` (owner-facing label)."""
    text = name.replace("_", " ").replace(".", " ").strip()
    return text[:1].upper() + text[1:] if text else name


def mention_for(kind: BindingKind, target_id: int) -> str:
    """Discord mention markup for a bound target."""
    if kind is BindingKind.ROLE:
        return f"<@&{target_id}>"
    if kind is BindingKind.MEMBER:
        return f"<@{target_id}>"
    return f"<#{target_id}>"


async def _commit(
    interaction: discord.Interaction,
    subsystem: str,
    spec: BindingSpec,
    target_id: int | None,
    parent_message: discord.Message | None,
) -> None:
    """Set (``target_id``) or clear (``None``) the binding, then confirm."""
    from services.binding_mutation import (
        BindingMutationError,
        BindingMutationPipeline,
        UnauthorizedBindingMutationError,
    )

    guild = interaction.guild
    actor = interaction.user
    if guild is None or not isinstance(actor, discord.Member):
        await interaction.response.send_message(
            "❌ This can only be changed inside a server.",
            ephemeral=True,
        )
        return
    label = humanize(spec.name)
    pipeline = BindingMutationPipeline()
    try:
        if target_id is None:
            await pipeline.clear_binding(
                guild=guild,
                subsystem=subsystem,
                binding_name=spec.name,
                kind=spec.kind,
                actor=actor,
            )
        else:
            await pipeline.set_binding(
                guild=guild,
                subsystem=subsystem,
                binding_name=spec.name,
                kind=spec.kind,
                target_id=target_id,
                actor=actor,
            )
    except UnauthorizedBindingMutationError:
        await interaction.response.send_message(
            f"❌ You don't have permission to change **{label}**.",
            ephemeral=True,
        )
        return
    except BindingMutationError as exc:
        logger.warning(
            "settings binding edit failed (%s.%s, guild=%d): %s",
            subsystem,
            spec.name,
            guild.id,
            exc,
        )
        await interaction.response.send_message(
            f"❌ Could not change **{label}**: {exc!s:.200}",
            ephemeral=True,
        )
        return

    if target_id is None:
        message = f"✅ **{label}** is no longer set."
    else:
        message = f"✅ **{label}** → {mention_for(spec.kind, target_id)}"
        warning = (
            public_channel_warning(guild, subsystem, spec.name, target_id)
            if spec.kind is BindingKind.CHANNEL
            else None
        )
        if warning:
            message += "\n" + warning
    await interaction.response.send_message(
        message,
        ephemeral=True,
        allowed_mentions=discord.AllowedMentions.none(),
    )
    await _refresh_parent(interaction, subsystem, parent_message)


def public_channel_warning(
    guild: discord.Guild,
    subsystem: str,
    name: str,
    target_id: int,
) -> str | None:
    """Warn at save time when a staff-only slot now points at a public channel.

    The 2026-12-21 re-test routed the events log to #announcements from
    Settings and saw no warning until it opened a separate status page.
    """
    from core.runtime import resources
    from utils.channel_privacy import is_log_destination, public_log_warning

    if not is_log_destination(subsystem, name):
        return None
    channel = resources.resolve_channel(guild, channel_id=target_id)
    return public_log_warning(channel)


async def _refresh_parent(
    interaction: discord.Interaction,
    subsystem: str,
    parent_message: discord.Message | None,
) -> None:
    if parent_message is None:
        return
    try:
        from views.settings.subsystem_view import build_subsystem_embed

        embed = await build_subsystem_embed(interaction, subsystem)
        await parent_message.edit(embed=embed)
    except Exception as exc:  # noqa: BLE001 — soft-fail, the write already landed
        logger.debug("binding edit: parent refresh failed: %s", exc)


def _build_picker(
    subsystem: str,
    spec: BindingSpec,
    parent_message: discord.Message | None,
) -> discord.ui.Item:
    placeholder = f"Pick the {humanize(spec.name).lower()}…"[:150]

    async def _on_pick(interaction: discord.Interaction, picked_id: int) -> None:
        await _commit(interaction, subsystem, spec, picked_id, parent_message)

    if spec.kind is BindingKind.ROLE:
        select: discord.ui.Item = discord.ui.RoleSelect(
            placeholder=placeholder,
            min_values=1,
            max_values=1,
            row=0,
        )
    elif spec.kind is BindingKind.MEMBER:
        select = discord.ui.UserSelect(
            placeholder=placeholder,
            min_values=1,
            max_values=1,
            row=0,
        )
    else:
        select = discord.ui.ChannelSelect(
            placeholder=placeholder,
            channel_types=_CHANNEL_TYPES[spec.kind],
            min_values=1,
            max_values=1,
            row=0,
        )

    async def _callback(interaction: discord.Interaction) -> None:
        values = getattr(select, "values", None) or []
        if not values:
            from core.runtime.interaction_helpers import safe_defer

            await safe_defer(interaction)
            return
        await _on_pick(interaction, int(values[0].id))

    select.callback = _callback  # type: ignore[method-assign,attr-defined]
    return select


class _ClearButton(discord.ui.Button):
    def __init__(
        self,
        subsystem: str,
        spec: BindingSpec,
        parent_message: discord.Message | None,
    ) -> None:
        super().__init__(label="Clear", style=discord.ButtonStyle.secondary, row=1)
        self.subsystem = subsystem
        self.spec = spec
        self.parent_message = parent_message

    async def callback(self, interaction: discord.Interaction) -> None:
        await _commit(interaction, self.subsystem, self.spec, None, self.parent_message)


class BindingSelectView(BaseView):
    """Ephemeral picker for one binding: native select + Clear."""

    def __init__(
        self,
        author: discord.Member | discord.User,
        subsystem: str,
        spec: BindingSpec,
        parent_message: discord.Message | None,
    ) -> None:
        super().__init__(author, timeout=180)
        self.subsystem = subsystem
        self.spec = spec
        self.add_item(_build_picker(subsystem, spec, parent_message))
        self.add_item(_ClearButton(subsystem, spec, parent_message))


def editable_bindings(subsystem: str) -> list[BindingSpec]:
    """Declared bindings of ``subsystem`` this widget can edit."""
    from core.runtime.subsystem_schema import get_schema

    schema = get_schema(subsystem)
    if schema is None:
        return []
    return [b for b in schema.bindings if b.kind in EDITABLE_BINDING_KINDS]


async def dispatch_edit_binding(
    interaction: discord.Interaction,
    subsystem: str,
    name: str,
) -> None:
    """Reply with the picker for ``subsystem.name`` (ephemeral)."""
    spec = next((b for b in editable_bindings(subsystem) if b.name == name), None)
    if spec is None:
        await interaction.response.send_message(
            "❌ That channel/role slot no longer exists.",
            ephemeral=True,
        )
        return
    hint = f"\n-# {spec.hint}" if spec.hint else ""
    await interaction.response.send_message(
        f"Pick the **{humanize(spec.name)}**, or press **Clear** to unset it.{hint}",
        view=BindingSelectView(interaction.user, subsystem, spec, interaction.message),
        ephemeral=True,
    )


__all__ = [
    "EDITABLE_BINDING_KINDS",
    "BindingSelectView",
    "dispatch_edit_binding",
    "editable_bindings",
    "humanize",
    "mention_for",
]
