"""Apply a reviewed Welcome choice through individually audited writes."""

from __future__ import annotations

import logging
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING

import discord

from core.runtime.guild_resources import resolve_channel, resolve_member, resolve_role
from services import setup_access, setup_session, welcome_config
from services.setup_capabilities import Action, assess

if TYPE_CHECKING:
    from services.welcome_config import WelcomePolicy

logger = logging.getLogger(__name__)
_saving: set[int] = set()
_REVIEW = "Open /setup again to check Welcome before saving."
_CHANGED = "Welcome changed while this screen was open. " + _REVIEW


@dataclass(frozen=True)
class WelcomeChoice:
    """Snapshot of the displayed choices, including names behind mentions."""

    policy: WelcomePolicy
    channel_id: int
    channel_name: str | None
    role_id: int | None
    role_name: str | None

    def problem(self, guild: discord.Guild, actor: discord.Member) -> str:
        channel = resolve_channel(guild, channel_id=self.channel_id)
        if (
            not isinstance(channel, discord.TextChannel)
            or channel.name != self.channel_name
            or channel.permissions_for(actor).view_channel is not True
        ):
            return "Choose a visible text channel again. It may have changed."
        if not assess(Action.EMBED, guild, channel=channel).available:
            return "Choose a channel where I have View Channel, Send Messages and Embed Links."
        if (
            self.policy.card_enabled
            and not assess(Action.FILE, guild, channel=channel).available
        ):
            return (
                "Allow Attach Files or turn off welcome cards in `!settings` → Welcome."
            )
        if self.role_id is not None:
            role = resolve_role(guild, role_id=self.role_id)
            if role is None or role.name != self.role_name:
                return "The newcomer role changed. Choose it again."
            check = assess(Action.MANAGE_ROLE, guild, role=role)
            if not check.available:
                return "Cannot assign the newcomer role. " + check.reason
        return ""

    def changes(self) -> list[tuple[str, object, WelcomePolicy]]:
        """Only change reviewed differences. Activate the master last."""
        plan: list[tuple[str, object, WelcomePolicy]] = []
        current = self.policy
        if current.channel_id != self.channel_id:
            current = replace(current, channel_id=self.channel_id)
            plan.append(("channel", str(self.channel_id), current))
        if current.entry_role_id != self.role_id:
            current = replace(current, entry_role_id=self.role_id)
            plan.append(("entry_role", str(self.role_id or ""), current))
        if not current.join_enabled:
            current = replace(current, join_enabled=True)
            plan.append(("join_enabled", True, current))
        if not current.enabled:
            plan.append(("enabled", True, replace(current, enabled=True)))
        return plan

    async def save(self, guild: discord.Guild, actor_id: int) -> str:
        """Return a repair message on failure. Other writers can still race us."""
        from services.settings_mutation import SettingsMutationPipeline

        if guild.id in _saving:
            return "Another Welcome save is in progress. " + _REVIEW
        _saving.add(guild.id)
        progress = ""
        try:
            expected = self.policy
            plan = self.changes()
            while True:
                if await welcome_config.load_policy(guild.id) != expected:
                    return progress + _CHANGED
                session = await setup_session.resume_session(guild.id)
                actor = resolve_member(guild, actor_id)
                if (
                    actor is None
                    or actor.guild is not guild
                    or not setup_access.can_apply_setup(actor, session)
                ):
                    return progress + "Setup access changed. Reopen /setup privately."
                problem = self.problem(guild, actor)
                if problem:
                    return progress + problem
                if not plan:
                    return ""
                name, value, expected = plan.pop(0)
                progress = "Some changes may already be saved. "
                result = await SettingsMutationPipeline().set_value(
                    guild, "welcome", name, value, actor, actor_type="user"
                )
                progress = "Some changes were saved. "
                if not result.event_emitted:
                    return progress + "I couldn't notify other features. " + _REVIEW
        except Exception:
            logger.warning("Welcome setup verification failed (guild=%s)", guild.id)
            return progress + "I couldn't verify the save. " + _REVIEW
        finally:
            _saving.discard(guild.id)
