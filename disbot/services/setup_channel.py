"""Auto-managed private setup channel.

An explicit workspace request can create a private ``#superbot-setup``.
Opening setup or joining a server does not rewrite existing overwrites.
Only an explicitly delegated member change should update workspace access.

This module owns the idempotent "ensure" operation.  The actual
Discord channel creation routes through
:func:`core.runtime.guild_resources.ensure_channel` — the canonical
infrastructure primitive on the S4.5 no-silent-auto-create allowlist.

Best-effort privacy contract:

* ``@everyone`` is denied ``view_channel``.
* Every role whose Discord permission set includes ``administrator``
  is denied ``view_channel`` explicitly (defence-in-depth — Discord's
  admin override means admins can still see the channel via role
  permissions, but the explicit overwrite is what an audit reads).
* Bot, server owner, and every delegated setup admin id get a
  positive overwrite granting view + send + history.

Operator-visible copy must say:

    Admins may still see this channel depending on Discord permissions.
    Setup actions are protected by interaction checks.

— because Discord's administrator permission can override a
view-channel denial regardless of overwrite order.  The real security
boundary is :func:`services.setup_access.can_apply_setup`.

Constraints preserved:

* No ``guild.create_text_channel`` call here — that lives in
  ``guild_resources.ensure_channel``.
* No DB writes here. The caller updates ``setup_session`` with the
  new channel id via the standard ``start_session`` upsert.
* No required permissions raise; missing perms / HTTP failures
  surface as ``(None, False)`` and the caller falls back to
  ``post_launcher`` (which already DMs the owner if no channel is
  sendable).

The channel name is namespaced so it does not collide with
operator-named "setup" channels.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import TYPE_CHECKING, Literal

import discord

from core.runtime.guild_resources import ensure_channel, resolve_channel, resolve_member
from services import setup_access
from services.setup_capabilities import Action, assess, private_channel

if TYPE_CHECKING:
    from services.setup_session import SetupSession

logger = logging.getLogger("bot.services.setup_channel")

#: Channel name for the bot-managed setup workspace. Namespaced so
#: operator-created "setup" channels are not accidentally adopted.
SETUP_CHANNEL_NAME = "superbot-setup"

#: Public note rendered alongside any UI that surfaces the setup
#: channel.  Discord's administrator permission can override a
#: ``view_channel`` denial regardless of overwrite order, so the
#: explicit admin-role denial is best-effort.  The actual security
#: boundary for setup actions is
#: :func:`services.setup_access.can_apply_setup` — the interaction
#: checks on every mutating button.
PRIVACY_NOTE = (
    "Admins may still see this channel depending on Discord permissions. "
    "Setup actions are protected by interaction checks."
)


def _allow_overwrite() -> discord.PermissionOverwrite:
    """Standard "may use the setup channel" overwrite."""
    return discord.PermissionOverwrite(
        view_channel=True,
        send_messages=True,
        read_message_history=True,
    )


def _bot_overwrite() -> discord.PermissionOverwrite:
    """Only the permissions needed to post and resume the wizard."""
    return discord.PermissionOverwrite(
        view_channel=True,
        send_messages=True,
        embed_links=True,
        read_message_history=True,
    )


def _deny_view_overwrite() -> discord.PermissionOverwrite:
    """Standard "do not see this channel" overwrite."""
    return discord.PermissionOverwrite(view_channel=False)


def _private_overwrites(
    guild: discord.Guild,
    *,
    session: SetupSession | None = None,
) -> dict[discord.Member | discord.Role, discord.PermissionOverwrite]:
    """Build the permission overwrite set for the private setup channel.

    Layout:

    * ``@everyone`` — denied ``view_channel``.
    * Every role flagged ``administrator=True`` — denied
      ``view_channel`` explicitly.  Discord's admin override can still
      reveal the channel; this is defence-in-depth that an audit
      reader can see.
    * Bot — full read/write/manage.
    * Server owner — read/write.
    * Every delegated setup admin id on ``session`` — read/write.
      Ids that don't resolve to a current member are skipped (the
      member may have left the guild).

    Pass ``session=None`` (legacy call sites) for the owner-and-bot-only
    layout.  All Phase 1+ call sites should pass the resolved session
    so the overwrites match the access tier.
    """
    overwrites: dict[discord.Member | discord.Role, discord.PermissionOverwrite] = {
        guild.default_role: _deny_view_overwrite(),
    }
    # Deny administrator roles explicitly so an audit reading the
    # overwrite set sees the intent.  Discord may still let admins
    # view via the admin permission flag — see PRIVACY_NOTE.
    for role in getattr(guild, "roles", ()):
        if role.id == guild.default_role.id:
            continue
        perms = getattr(role, "permissions", None)
        if perms is not None and getattr(perms, "administrator", False):
            overwrites[role] = _deny_view_overwrite()
    if guild.me is not None:
        overwrites[guild.me] = _bot_overwrite()
    if guild.owner is not None:
        overwrites[guild.owner] = _allow_overwrite()
    if session is not None:
        for delegated_id in session.delegated_admins:
            # Cache-only lookup via the project's canonical resolver
            # (S5 invariant — no raw guild.get_member outside
            # core.runtime.guild_resources).
            member = resolve_member(guild, delegated_id)
            if member is None:
                # Member left the guild or is uncached — skip; the
                # session row still holds the id so a future
                # recompute picks them up if they rejoin.
                continue
            overwrites[member] = _allow_overwrite()
    return overwrites


def workspace_is_private(
    guild: discord.Guild,
    channel: object,
    session: SetupSession | None,
) -> bool:
    """Check current overwrites and posting access. Never repair on read.

    The stored id can also belong to a public launcher. A name match or
    an everyone denial alone cannot rule out member or role overrides.
    Administrators always bypass Discord channel overwrites.
    """
    me = guild.me
    if (
        me is None
        or not isinstance(channel, discord.TextChannel)
        or channel.guild.id != guild.id
        or channel.name != SETUP_CHANNEL_NAME
        or (session is not None and session.guild_id != guild.id)
        or not assess(Action.EMBED, guild, channel=channel).available
    ):
        return False

    return private_channel(
        guild,
        channel,
        allowed_members=session.delegated_admins if session else (),
    )


async def ensure_setup_channel(
    guild: discord.Guild,
    *,
    existing_channel_id: int | None = None,
    allow_create: bool = True,
    session: SetupSession | None = None,
) -> tuple[discord.TextChannel | None, bool]:
    """Reuse only an authorized workspace or create one on explicit request.

    Never adopt or change an unrelated channel, including a public one
    called #superbot-setup. Refuse an unavailable workspace without
    clearing the stored pointer or publishing a replacement wizard.
    """
    if session is not None and session.guild_id != guild.id:
        return None, False
    if existing_channel_id is not None:
        existing = guild.get_channel(existing_channel_id)
        if (
            isinstance(existing, discord.TextChannel)
            and existing.name == SETUP_CHANNEL_NAME
        ):
            if workspace_is_private(guild, existing, session):
                return existing, False
            return None, False

    if not allow_create:
        return None, False

    # ensure_channel returns an existing namesake unchanged. A name
    # alone is no proof of ownership for eventual channel cleanup.
    if resolve_channel(guild, name=SETUP_CHANNEL_NAME) is not None:
        return None, False
    if not assess(Action.WORKSPACE, guild).available:
        return None, False

    try:
        channel = await ensure_channel(
            guild,
            SETUP_CHANNEL_NAME,
            kind="text",
            category=None,
            overwrites=_private_overwrites(guild, session=session),
        )
    except discord.Forbidden as exc:
        logger.warning(
            "setup_channel: forbidden creating #%s in guild %d: %s",
            SETUP_CHANNEL_NAME,
            guild.id,
            exc,
        )
        return None, False
    except discord.HTTPException as exc:
        logger.warning(
            "setup_channel: HTTP error creating #%s in guild %d: %s",
            SETUP_CHANNEL_NAME,
            guild.id,
            exc,
        )
        return None, False

    if not isinstance(channel, discord.TextChannel) or not workspace_is_private(
        guild, channel, session
    ):
        logger.warning(
            "setup_channel: cannot verify workspace privacy or access for guild %d",
            guild.id,
        )
        return None, False

    return channel, True


async def recompute_setup_channel_overwrites(
    guild: discord.Guild,
    session: SetupSession | None,
    *,
    channel: discord.TextChannel | None = None,
) -> bool:
    """Rebuild and apply the setup channel's permission overwrites.

    Called from the delegate / undelegate flows so the channel's
    overwrites stay in sync with ``session.delegated_admins``.
    Never touch a public launcher or a renamed channel.

    ``channel`` may be passed explicitly; otherwise the helper looks
    it up via ``session.setup_channel_id``.  When the channel cannot
    be resolved, the function returns ``False`` (caller can decide
    to re-create the channel).
    """
    target = channel
    if target is None and session is not None and session.setup_channel_id is not None:
        cached = guild.get_channel(session.setup_channel_id)
        if isinstance(cached, discord.TextChannel):
            target = cached
    if target is None:
        logger.info(
            "setup_channel: recompute skipped — no channel resolved (guild=%d)",
            guild.id,
        )
        return False
    # A revoked delegate may still have a member grant, so validate
    # the base denial here before replacing that grant. Never change
    # visibility in a public launcher channel such as #general.
    if (
        target.guild.id != guild.id
        or target.name != SETUP_CHANNEL_NAME
        or (session is not None and session.guild_id != guild.id)
        or target.overwrites_for(guild.default_role).view_channel is not False
        or guild.me is None
        or target.permissions_for(guild.me).manage_roles is not True
    ):
        return False
    return await _apply_overwrites(target, guild, session=session)


async def _apply_overwrites(
    channel: discord.TextChannel,
    guild: discord.Guild,
    *,
    session: SetupSession | None,
) -> bool:
    """Apply the computed overwrite set to ``channel``.  Best-effort.

    Returns ``True`` on a successful edit (or no-op when there is
    nothing to apply), ``False`` when Discord refused / errored.
    """
    # discord.TextChannel.edit accepts a wider Mapping union than the
    # dict[Member | Role, ...] our builder returns; cast to the
    # builder's narrower shape so mypy accepts the call without
    # losing the runtime structure check.
    from typing import cast

    overwrites_dict = _private_overwrites(guild, session=session)
    overwrites = cast(
        "dict[discord.Role | discord.Member | discord.Object, discord.PermissionOverwrite]",
        overwrites_dict,
    )
    try:
        await channel.edit(
            overwrites=overwrites,
            reason="setup_channel.recompute_overwrites",
        )
    except discord.Forbidden as exc:
        logger.warning(
            "setup_channel: forbidden editing overwrites on #%s (guild=%d): %s",
            channel.name,
            guild.id,
            exc,
        )
        return False
    except discord.HTTPException as exc:
        logger.warning(
            "setup_channel: HTTP error editing overwrites on #%s (guild=%d): %s",
            channel.name,
            guild.id,
            exc,
        )
        return False
    return True


async def delete_setup_channel(
    guild: discord.Guild,
    channel_id: int,
    *,
    reason: str = "Setup complete - operator confirmed auto-cleanup",
    session: SetupSession | None = None,
) -> bool:
    """Refuse an unverified, renamed, public or inaccessible workspace."""
    channel = guild.get_channel(channel_id)
    if (
        not isinstance(channel, discord.TextChannel)
        or channel.id != channel_id
        or channel.name != SETUP_CHANNEL_NAME
        or guild.me is None
        or (session is not None and session.guild_id != guild.id)
        or not private_channel(
            guild,
            channel,
            allowed_members=session.delegated_admins if session else (),
        )
        or channel.permissions_for(guild.me).manage_channels is not True
    ):
        return False

    try:
        await channel.delete(reason=reason)
    except discord.NotFound:
        return True
    except discord.Forbidden as exc:
        logger.warning(
            "setup_channel: forbidden deleting channel %d in guild %d: %s",
            channel_id,
            guild.id,
            exc,
        )
        return False
    except discord.HTTPException as exc:
        logger.warning(
            "setup_channel: HTTP error deleting channel %d in guild %d: %s",
            channel_id,
            guild.id,
            exc,
        )
        return False
    return True


CleanupReason = Literal[
    "ok",
    "not_complete",
    "draft_not_empty",
    "channel_id_mismatch",
    "channel_renamed",
    "channel_missing",
    "unauthorized",
    "delete_failed",
]


@dataclass(frozen=True)
class CleanupResult:
    """Outcome of :func:`cleanup_setup_channel_after_completion`.

    ``reason="ok"`` is the only success state; any other value
    surfaces an operator-facing explanation of why the cleanup was
    refused.  ``detail`` is a short human-readable string suitable
    for an ephemeral reply.
    """

    reason: CleanupReason
    detail: str


async def cleanup_setup_channel_after_completion(
    guild: discord.Guild,
    session: SetupSession | None,
    *,
    actor: discord.Member,
) -> CleanupResult:
    """Delete ``#superbot-setup`` after a successful Final Review apply.

    Verify current authority, an empty draft and an intact workspace.
    An unavailable channel is not evidence that it was deleted. Keep
    both session pointers unless Discord confirms the deletion.
    """
    if session is None or session.setup_status != "complete":
        return CleanupResult(
            reason="not_complete",
            detail=(
                "Setup isn't complete yet — finish a Final Review apply "
                "before deleting the setup channel."
            ),
        )

    if (
        session.guild_id != guild.id
        or actor.guild.id != guild.id
        or not setup_access.can_apply_setup(actor, session)
    ):
        return CleanupResult(
            reason="unauthorized",
            detail=(
                "Only the server owner or a delegated setup admin can "
                "delete the setup channel."
            ),
        )

    try:
        from services import setup_draft as _draft

        pending = await _draft.count(guild.id)
    except Exception:
        logger.exception(
            "cleanup_setup_channel: setup_draft.count failed (guild=%d)",
            guild.id,
        )
        return CleanupResult(
            reason="delete_failed",
            detail=(
                "Couldn't read the staged-ops count — see logs.  Re-run "
                "Final Review or try again later."
            ),
        )
    if pending > 0:
        return CleanupResult(
            reason="draft_not_empty",
            detail=(
                f"There are still **{pending}** staged operation(s) — "
                "Final Review left them in the draft for recovery.  "
                "Apply them (or run `/setup-reset`) before deleting the "
                "channel."
            ),
        )

    if session.setup_channel_id is None:
        return CleanupResult(
            reason="channel_missing",
            detail=("No setup channel is recorded for this guild — nothing to delete."),
        )

    channel = guild.get_channel(session.setup_channel_id)
    if not isinstance(channel, discord.TextChannel):
        return CleanupResult(
            reason="channel_missing",
            detail="I couldn't verify the setup channel. I kept its saved reference.",
        )

    if channel.id != session.setup_channel_id:
        return CleanupResult(
            reason="channel_id_mismatch",
            detail=(
                "The session's setup_channel_id doesn't match the "
                "resolved channel; refusing to delete."
            ),
        )

    if channel.name != SETUP_CHANNEL_NAME:
        return CleanupResult(
            reason="channel_renamed",
            detail=(
                f"The channel has been renamed to `#{channel.name}` — "
                "refusing to delete an operator-renamed channel."
            ),
        )

    deleted = await delete_setup_channel(guild, channel.id, session=session)
    if not deleted:
        return CleanupResult(
            reason="delete_failed",
            detail=(
                "I could not delete the channel. Check its privacy and "
                "my Manage Channels permission."
            ),
        )

    try:
        await set_session_channel_id(guild.id, None)
    except Exception:
        logger.exception(
            "cleanup_setup_channel: nulling channel id failed after delete",
        )
    try:
        await set_session_message_id(guild.id, None)
    except Exception:
        logger.exception(
            "cleanup_setup_channel: nulling message id failed after delete",
        )

    return CleanupResult(
        reason="ok",
        detail="Setup channel deleted. Use `/setup` to review access again.",
    )


async def set_session_channel_id(guild_id: int, channel_id: int | None) -> None:
    """Thin shim around :func:`services.setup_session.set_setup_channel_id`.

    Defined here so the cleanup helper can defer the lazy import to
    a single seam (avoiding the cyclic-import risk of pulling
    ``services.setup_session`` at module-load time).
    """
    from services import setup_session as svc

    await svc.set_setup_channel_id(guild_id, channel_id)


async def set_session_message_id(guild_id: int, message_id: int | None) -> None:
    """Thin shim around :func:`services.setup_session.set_setup_message_id`."""
    from services import setup_session as svc

    await svc.set_setup_message_id(guild_id, message_id)


__all__ = [
    "PRIVACY_NOTE",
    "SETUP_CHANNEL_NAME",
    "CleanupReason",
    "CleanupResult",
    "cleanup_setup_channel_after_completion",
    "delete_setup_channel",
    "ensure_setup_channel",
    "recompute_setup_channel_overwrites",
    "workspace_is_private",
]
