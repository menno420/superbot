"""Feature-scoped access projection for setup. No writes or admission decisions."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from services.setup_capabilities import Action, Capability, Status, assess
from services.setup_permission_guide import PERMISSIONS

if TYPE_CHECKING:
    import discord

    from services.setup_session import SetupSession

# Options drive only the private review. Wizard steps retain their own storage.
FEATURES = {
    "chat": "Help, games & economy menus",
    "reminders": "Reminder delivery",
    "polls": "Reaction polls",
    "ai": "AI replies",
    "files": "Pictures & files",
    "welcome": "Welcome messages",
    "logging": "Private logs",
    "roles": "Automatic role assignments",
    "ticket": "Private tickets",
    "automod": "Spam cleanup here",
    "timeout": "Timeout members",
    "kick": "Kick members",
    "ban": "Ban members",
    "workspace": "Private setup channel",
}
DEFAULTS = frozenset({"chat", "reminders", "polls"})
_CHECKS = {
    "chat": (Action.EMBED,),
    "reminders": (Action.POST,),
    "polls": (Action.EMBED, Action.REACT),
    "ai": (Action.POST,),
    "files": (Action.FILE,),
    "roles": (Action.CREATE_ROLE,),
    "ticket": (Action.TICKET,),
    "automod": (Action.CLEANUP,),
    "timeout": (Action.TIMEOUT,),
    "kick": (Action.KICK,),
    "ban": (Action.BAN,),
    "workspace": (Action.WORKSPACE,),
}


@dataclass(frozen=True)
class Review:
    level: str
    lines: tuple[str, ...]
    missing: tuple[str, ...]
    can_create: bool
    can_make_role: bool
    can_post: bool

    def summary(self, *, limit: int = 2000) -> str:
        result = [f"**{self.level}** · Discord access for your choices", *self.lines]
        if self.missing:
            result.append(
                "**Missing for these actions** · "
                + ", ".join(PERMISSIONS[key].name for key in self.missing)
            )
        result.append(
            "Member rights, feature settings and quotas still apply. No changes made."
        )
        while len("\n".join(result)) > limit and len(result) > 4:
            # Keep the permission list and the action controls intact on mobile.
            result.pop(-3 if self.missing else -2)
            result[-1] = (
                "Select fewer features for details. Settings and quotas still apply."
            )
        return "\n".join(result)


async def cleanup_summary(
    guild: discord.Guild, viewer: discord.Member | None = None
) -> str:
    """Check bot access on cached text channels. Only show examples visible to the caller."""
    from services.automod_config import load_policy

    try:
        policy = await load_policy(guild.id)
        if not policy.enabled:
            return "Automod is off. Enable it only if you want automatic filtering."
        if not policy.any_rule_enabled:
            return "Automod is on with no active rules. Choose a rule in Automod."
        channels = guild.text_channels
        if not channels or guild.unavailable:
            return "Text channels unavailable. Check again."
        covered = exempt = unknown = 0
        examples: list[str] = []
        working: list[str] = []
        for target in channels:
            if target.id in policy.exempt_channel_ids:
                exempt += 1
                continue
            result = assess(Action.CLEANUP, guild, channel=target)
            if result.available:
                covered += 1
            elif result.status is Status.UNKNOWN:
                unknown += 1
                continue
            sample_list = working if result.available else examples
            if (
                len(sample_list) < 3
                and viewer is not None
                and viewer.guild.id == guild.id
                and target.permissions_for(viewer).view_channel
            ):
                sample_list.append(target.mention)
        total = len(channels) - exempt
        blocked = total - covered - unknown
        lines = [
            "Automod on. "
            + ("Spam rule on." if policy.spam_enabled else "Spam rule off.")
        ]
        if not total:
            return lines[0] + " All text channels are exempt."
        lines.append(
            f"Cleanup access in {covered} of {total} non-exempt text channels. {exempt} exempt."
        )
        if working:
            lines.append("Access confirmed in " + ", ".join(working) + ".")
        if blocked:
            sample = " including " + ", ".join(examples) if examples else ""
            lines.append(
                f"Missing access in {blocked}{sample}. Check View Channel and Manage Messages on the category or channel only where wanted."
            )
        if unknown:
            lines.append(f"Could not verify {unknown}. Check again.")
        return " ".join(lines)
    except Exception:  # noqa: BLE001 - never treat a failed permission or policy read as success
        return "Could not verify Automod cleanup. Check again."


async def _configured(key: str, guild: discord.Guild, channel: Any, bot: Any) -> str:
    """Return a limitation, or an empty string after a positive check."""
    if key == "ai":
        from services.ai_readiness_service import STATUS_OK, scan

        report = await scan(guild.id, bot=bot, channel=channel)
        checks = {f.name: f.status for f in report.findings}
        if checks.get("ai_enabled") != STATUS_OK:
            return "AI is off or unconfigured. Review AI settings."
        if any(
            checks.get(name) != STATUS_OK
            for name in ("provider_configured", "resolver_decision", "bot_permissions")
        ):
            return "Check AI settings, provider or channel rules."
    if key == "ticket":
        from services import ticket_service

        cfg = await ticket_service.get_config(guild.id)
        if cfg is None or not cfg.enabled:
            return "Off or unconfigured. Pick an existing staff role to set up."
        if ticket_service.setup_issue(guild, cfg.staff_role_id, cfg.log_channel_id):
            return "Check the staff role and private transcript destination."
        if cfg.category_id and not guild.get_channel(cfg.category_id):
            return "Ticket category unavailable. Review the binding."
    if key == "welcome":
        from services.welcome_config import load_policy

        welcome = await load_policy(guild.id)
        if not welcome.enabled or not welcome.join_enabled:
            return "Off. Use the greeting step only if wanted."
        if (
            not welcome.channel_id
            or not assess(
                Action.POST, guild, channel=guild.get_channel(welcome.channel_id)
            ).available
        ):
            return "Choose an existing channel where I can post."
    if key == "logging":
        from services import server_logging, server_logging_config

        if not (await server_logging_config.load_policy(guild.id)).enabled:
            return "Off. Pick an existing staff channel to set up."
        roles = await server_logging.log_staff_roles(guild)
        for route in ("mod", "events"):
            target = await server_logging.resolve_log_channel(guild, route)
            if not assess(
                Action.PRIVATE_LOG, guild, channel=target, staff_roles=roles
            ).available:
                return "Choose a private staff channel with posting and embeds."
    if key == "automod":
        from services.automod_config import load_policy as spam_policy

        policy = await spam_policy(guild.id)
        if not policy.enabled or not policy.any_rule_enabled:
            return "Filter off. No messages will be removed by this check."
        if channel.id in policy.exempt_channel_ids:
            return "This channel is exempt from Automod."
    if key == "roles":
        return "Choose a non-managed role below mine. Each assignment is checked separately."
    if key in {"kick", "ban", "timeout"}:
        return "Permission present. Target must be below me and the acting moderator."
    return ""


async def review(
    guild: discord.Guild,
    channel: Any,
    bot: Any,
    selected: frozenset[str],
    *,
    session: SetupSession | None = None,
) -> Review:
    """Rebuild from the current Discord cache and the selected features' real owners."""
    from services.command_access_service import get_policy_snapshot

    can_post = assess(Action.POST, guild, channel=channel).available
    create = assess(Action.CREATE_CHANNEL, guild).available
    roles = assess(Action.CREATE_ROLE, guild).available
    lines = [
        f"Create channels · {'yes' if create else 'no'}   |   Create roles · {'yes' if roles else 'no'}"
    ]
    try:
        policy = await get_policy_snapshot(guild.id)
        allowed = policy.mode in (None, "all_channels") or (
            policy.mode == "selected_channels"
            and getattr(channel, "id", None) in policy.allowed_channels
        )
        policy_note = (
            "" if allowed else "Member commands restricted here by server policy."
        )
    except Exception:  # noqa: BLE001 - no policy verdict on storage failure
        policy_note = "Member command policy unavailable. Check again."
    if policy_note:
        lines.append(policy_note)
    if not can_post:
        elsewhere = any(
            assess(Action.POST, guild, channel=c).available
            for c in getattr(guild, "text_channels", ())
        )
        lines.append(
            "Cannot post here. Try another accessible channel."
            if elsewhere
            else "No writable text channel verified. Use private setup here."
        )
    ready = not policy_note and can_post
    missing: dict[str, None] = {}
    for key, label in FEATURES.items():
        if key not in selected:
            continue
        if key == "workspace" and session and session.setup_channel_id:
            from services.setup_channel import workspace_is_private

            if workspace_is_private(
                guild, guild.get_channel(session.setup_channel_id), session
            ):
                lines.append(f"{label} - reuse the verified staff channel.")
                continue
        checks: list[Capability] = [
            assess(a, guild, channel=channel) for a in _CHECKS.get(key, ())
        ]
        blocked = [c for c in checks if not c.available]
        if blocked:
            for check in blocked:
                missing.update(dict.fromkeys(check.missing))
            note = blocked[0].reason
            if key == "workspace":
                note = "Continue privately here without creating a channel."
            elif key == "ticket":
                note = "Skip tickets. Each request needs a private channel."
            elif key == "roles":
                note = (
                    "Assign roles by hand. Existing staff roles can still be selected."
                )
        else:
            try:
                note = await _configured(key, guild, channel, bot)
            except Exception:  # noqa: BLE001 - individual unavailable read
                note = "Could not verify settings. Check again."
        if note:
            ready = False
        lines.append(f"{label} · {note or 'access checked'}")
    # These are descriptions, never a permission hierarchy or a security gate.
    if not can_post:
        level = "Limited communication"
    elif selected <= {"reminders", "chat", "polls", "files"}:
        level = "Basic setup"
    elif ready:
        level = "Full for selected checks"
    elif (
        ("workspace" in selected and assess(Action.WORKSPACE, guild).available)
        or (
            selected & {"logging", "ticket"}
            and assess(Action.CREATE_LOG, guild).available
        )
    ) or (roles and "roles" in selected):
        level = "Automated where allowed"
    elif selected & {"logging", "welcome", "roles", "ticket"}:
        level = "Assisted setup"
    else:
        level = "Basic setup"
    return Review(level, tuple(lines), tuple(missing), create, roles, can_post)
