"""The everyday wizard steps: server type, greetings, spam, XP and command channels.

Each step shows what is saved now.  Choices are prepared for **Check changes**
like every other step, except command channels, which has its own audited
service and saves when you press Save (as the Support Tickets step does).
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass

import discord

from core.runtime.guild_resources import resolve_role
from core.runtime.interaction_helpers import safe_defer, safe_followup
from services import setup_access, setup_draft, setup_session
from services.invite_link import permission_view
from services.setup_capabilities import Action, assess, can_clean_up_anywhere
from services.setup_operations import SetupOperation
from services.setup_sections import REGISTRY, SetupSection
from services.setup_starters import (
    LOG_ACTIVITY,
    SERVER_TYPES,
    SPAM_FILTERS,
    XP_NAMES,
    XP_RATES,
    server_type,
    starter_changes,
)
from views.base import BaseView

logger = logging.getLogger("bot.views.setup.sections.basics")

_ALL = frozenset({"quick", "standard", "advanced"})
_LONGER = frozenset({"standard", "advanced"})
_PREPARED = "Prepared. Nothing changes until you apply it in **Check changes**."
_CMD_MODES = {
    "all_channels": "Anywhere on the server",
    "selected_channels": "Only in channels I choose",
    "disabled_except_bootstrap": "Off for members, admins only",
}


def _embed(title: str, about: str, now: str) -> discord.Embed:
    embed = discord.Embed(title=title, description=about, color=discord.Color.blurple())
    embed.add_field(name="Saved now", value=now[:1024], inline=False)
    return embed


async def _may_change(interaction: discord.Interaction) -> bool:
    """Acknowledge the press and check setup authority again."""
    if not await safe_defer(interaction):
        return False
    member = interaction.user
    try:
        session = await setup_session.resume_session(interaction.guild_id)
    except Exception:
        logger.exception("basics: resume_session failed")
        session = None
    if isinstance(member, discord.Member) and setup_access.can_apply_setup(
        member, session
    ):
        return True
    await safe_followup(
        interaction,
        "Only the server owner or a delegated setup admin can change setup.",
        ephemeral=True,
    )
    return False


async def _prepare(
    interaction: discord.Interaction,
    slug: str,
    changes: Sequence[tuple[str, str, object]],
    *,
    replace: bool = False,
) -> None:
    """Put ``set_setting`` changes on the Check changes list."""
    guild_id = interaction.guild_id
    try:
        if replace:
            rows = await setup_draft.list_by_section(guild_id, slug)
            await setup_draft.delete_by_ids(guild_id, [row.id for row in rows])
        for subsystem, name, value in changes:
            await setup_draft.append(
                SetupOperation(
                    kind="set_setting",
                    subsystem=subsystem,
                    setting_name=name,
                    value=value,
                    metadata={"source": "manual", "confidence": "high", "risk": "low"},
                ),
                guild_id=guild_id,
                actor_id=interaction.user.id,
                label=f"{subsystem}.{name}",
                section_slug=slug,
            )
        await setup_session.unmark_section_skipped(guild_id, slug)
    except Exception:
        logger.exception("basics: preparing %s failed", slug)
        await safe_followup(
            interaction,
            "I couldn't prepare that. Check changes before applying, then try again.",
            ephemeral=True,
        )
        return
    await safe_followup(
        interaction,
        _PREPARED if changes else "That is already how it is saved.",
        ephemeral=True,
    )


async def _need_permissions(interaction: discord.Interaction, why: str) -> None:
    extra = {}
    client_id = interaction.client.application_id
    if client_id:
        extra["view"] = permission_view(client_id, interaction.guild)
    await safe_followup(interaction, why, ephemeral=True, **extra)


# -- server type -------------------------------------------------------------


async def _chosen_settings(guild_id: int) -> set[tuple[str, str]]:
    """Settings this server chose itself; a starter set leaves them alone."""
    from services.settings_resolution import resolve_setting

    names = {(s, n) for preset in SERVER_TYPES for s, n, _ in preset.settings}
    names.update(("xp", name) for name in XP_NAMES)
    # Choices prepared in another step count too, though not applied yet.
    chosen = {
        (row.op.subsystem, row.op.setting_name)
        for row in await setup_draft.list_rows(guild_id)
        if row.section_slug != "server_type" and row.op.kind == "set_setting"
    }
    for subsystem, name in names:
        found = await resolve_setting(guild_id, subsystem, name, include_global=False)
        if found is not None and found.provenance != "default":
            chosen.add((subsystem, name))
    return chosen


class _ServerTypeSelect(discord.ui.Select):
    def __init__(self) -> None:
        super().__init__(
            placeholder="What kind of server is this?",
            options=[
                discord.SelectOption(
                    label=item.label,
                    value=item.key,
                    emoji=item.emoji,
                    description=item.blurb[:100],
                )
                for item in SERVER_TYPES
            ],
            row=0,
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        if not await _may_change(interaction):
            return
        preset = server_type(self.values[0])
        if preset is None:
            return
        try:
            chosen = await _chosen_settings(interaction.guild_id)
        except Exception:
            logger.exception("basics: reading chosen settings failed")
            await safe_followup(
                interaction, "I couldn't read your settings.", ephemeral=True
            )
            return
        await _prepare(
            interaction,
            "server_type",
            starter_changes(preset, chosen),
            replace=True,
        )
        if not can_clean_up_anywhere(interaction.guild):
            await _need_permissions(
                interaction, "To remove spam I also need to manage messages."
            )


class _ServerTypeView(BaseView):
    def __init__(self, author: discord.Member | discord.User) -> None:
        super().__init__(author, public=False, timeout=300)
        self.add_item(_ServerTypeSelect())


async def _server_type_embed(guild: discord.Guild) -> discord.Embed:
    from services.automod_config import load_policy

    on = (await load_policy(guild.id)).enabled
    return _embed(
        "✨ Server type",
        "Pick the closest match to prepare a set of safe defaults. "
        "It only fills in what you never chose yourself.",
        "Spam protection is on" if on else "Spam protection is off",
    )


# -- greetings ---------------------------------------------------------------


class _WelcomeView(BaseView):
    def __init__(self, author: discord.Member | discord.User, guild: discord.Guild):
        super().__init__(author, public=False, timeout=300)
        self.channel_id: int | None = None
        self.role_id: int | None = None
        self.role_picked = False
        self.add_item(_WelcomeChannel())
        if assess(Action.CREATE_ROLE, guild).available:
            self.add_item(_WelcomeRole())
        self.add_item(_WelcomeSave())


class _WelcomeChannel(discord.ui.ChannelSelect):
    def __init__(self) -> None:
        super().__init__(
            placeholder="Where should the welcome message appear?",
            channel_types=[discord.ChannelType.text],
            row=0,
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        self.view.channel_id = self.values[0].id
        await safe_defer(interaction)


class _WelcomeRole(discord.ui.RoleSelect):
    def __init__(self) -> None:
        super().__init__(
            placeholder="Role for newcomers (optional)", min_values=0, row=1
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        self.view.role_picked = True
        self.view.role_id = self.values[0].id if self.values else None
        await safe_defer(interaction)


class _WelcomeSave(discord.ui.Button):
    def __init__(self) -> None:
        super().__init__(
            label="Turn on greetings", style=discord.ButtonStyle.success, row=2
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        from services.welcome_config import load_policy
        from services.welcome_setup import WelcomeChoice

        if not await _may_change(interaction):
            return
        guild = interaction.guild
        view = self.view
        try:
            policy = await load_policy(guild.id)
        except Exception:
            logger.exception("basics: welcome policy read failed")
            await safe_followup(
                interaction, "I couldn't check your greetings.", ephemeral=True
            )
            return
        channel = guild.get_channel(view.channel_id or policy.channel_id or 0)
        if channel is None:
            await safe_followup(
                interaction, "Pick a welcome channel first.", ephemeral=True
            )
            return
        role_id = view.role_id if view.role_picked else policy.entry_role_id
        role = resolve_role(guild, role_id=role_id) if role_id else None
        choice = WelcomeChoice(
            policy,
            channel.id,
            channel.name,
            role_id,
            role.name if role else None,
        )
        problem = choice.problem(guild, interaction.user)
        if not problem and policy.dm_enabled and not policy.enabled:
            problem = "This would restart direct messages. Review `!settings` → Welcome first."
        if problem:
            await safe_followup(interaction, problem, ephemeral=True)
            return
        await _prepare(
            interaction,
            "welcome",
            [("welcome", name, value) for name, value, _ in choice.changes()],
            replace=True,
        )


async def _welcome_embed(guild: discord.Guild) -> discord.Embed:
    from services.welcome_config import load_policy

    policy = await load_policy(guild.id)
    channel = f"<#{policy.channel_id}>" if policy.channel_id else "no channel"
    role = f"<@&{policy.entry_role_id}>" if policy.entry_role_id else "none"
    state = "On" if policy.enabled and policy.join_enabled else "Off"
    return _embed(
        "👋 Greet new members",
        "Pick a welcome channel and an optional newcomer role.",
        f"{state} · {channel} · newcomer role: {role}",
    )


# -- staff role --------------------------------------------------------------

_STAFF = "Staff"
_staff_locks: dict[int, asyncio.Lock] = {}


async def _prepare_staff(interaction: discord.Interaction, role_id: int) -> None:
    await _prepare(
        interaction, "staff", [("moderation", "moderator_role", str(role_id))]
    )


class _StaffSelect(discord.ui.RoleSelect):
    def __init__(self) -> None:
        super().__init__(placeholder="Which role can warn and remove people?", row=0)

    async def callback(self, interaction: discord.Interaction) -> None:
        if await _may_change(interaction):
            await _prepare_staff(interaction, self.values[0].id)


class _CreateStaff(discord.ui.Button):
    def __init__(self) -> None:
        super().__init__(
            label="Create a Staff role for me",
            style=discord.ButtonStyle.secondary,
            row=1,
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        if not await _may_change(interaction):
            return
        lock = _staff_locks.setdefault(interaction.guild_id, asyncio.Lock())
        async with lock:  # two presses must not make two roles
            await self._find_or_create(interaction)

    async def _find_or_create(self, interaction: discord.Interaction) -> None:
        guild = interaction.guild
        for role in guild.roles:
            if role.name.casefold() == _STAFF.casefold() and not role.managed:
                await _prepare_staff(interaction, role.id)
                return
        from services.role_lifecycle_service import (
            RoleLifecycleRequest,
            RoleLifecycleService,
        )

        result = await RoleLifecycleService().apply(
            guild,
            RoleLifecycleRequest(operation="create", name=_STAFF),
            interaction.user,
            confirmed=True,
        )
        if not result.applied:
            logger.warning("basics: staff role create failed: %s", result.first_error)
            await safe_followup(
                interaction,
                "I couldn't make the role. Create one in Discord, then pick it here.",
                ephemeral=True,
            )
            return
        await safe_followup(
            interaction, f"I made the **{_STAFF}** role.", ephemeral=True
        )
        await _prepare_staff(interaction, result.applied[0].target_id)


class _StaffView(BaseView):
    def __init__(self, author: discord.Member | discord.User, guild: discord.Guild):
        super().__init__(author, public=False, timeout=300)
        self.add_item(_StaffSelect())
        if assess(Action.CREATE_ROLE, guild).available:
            self.add_item(_CreateStaff())


async def _staff_embed(guild: discord.Guild) -> discord.Embed:
    from services.settings_resolution import resolve_setting

    found = await resolve_setting(guild.id, "moderation", "moderator_role")
    value = str(getattr(found, "value", "") or "")
    return _embed(
        "🔨 Your staff",
        "Pick the role that may moderate. Making a new role happens right away.",
        f"<@&{value}>" if value.isdigit() else "No staff role yet",
    )


# -- spam --------------------------------------------------------------------


class _SpamSelect(discord.ui.Select):
    def __init__(self) -> None:
        super().__init__(
            placeholder="What should I clean up?",
            min_values=0,
            max_values=len(SPAM_FILTERS),
            options=[
                discord.SelectOption(label=label, value=key)
                for key, label in SPAM_FILTERS
            ],
            row=0,
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        if not await _may_change(interaction):
            return
        if not can_clean_up_anywhere(interaction.guild):
            await safe_followup(
                interaction,
                "Spam cleanup needs Manage Messages for me in a text channel.",
                ephemeral=True,
            )
            return
        changes = [("automod", "enabled", True)]
        changes += [("automod", key, key in self.values) for key, _ in SPAM_FILTERS]
        await _prepare(interaction, "spam", changes)


class _SpamView(BaseView):
    def __init__(self, author: discord.Member | discord.User) -> None:
        super().__init__(author, public=False, timeout=300)
        self.add_item(_SpamSelect())


async def _spam_embed(guild: discord.Guild) -> discord.Embed:
    from services.automod_config import load_policy

    policy = await load_policy(guild.id)
    on = [label for key, label in SPAM_FILTERS if getattr(policy, key)]
    return _embed(
        "🧹 Block spam and bad links",
        "Tick everything to clean up. Cleanup needs Manage Messages in each channel.",
        ", ".join(on) if policy.enabled and on else "Off",
    )


async def _recommended_spam(guild: discord.Guild) -> list[SetupOperation]:
    from services.automod_config import load_policy

    if (await load_policy(guild.id)).enabled or not can_clean_up_anywhere(guild):
        return []
    return [
        SetupOperation(
            kind="set_setting",
            subsystem="automod",
            setting_name=name,
            value=True,
            metadata={"source": "recommended", "confidence": "high", "risk": "low"},
        )
        for name in ("enabled", "spam_enabled", "mentions_enabled")
    ]


# -- XP speed ----------------------------------------------------------------


class _XpSelect(discord.ui.Select):
    def __init__(self) -> None:
        super().__init__(
            placeholder="How fast should members earn XP?",
            options=[
                discord.SelectOption(label=label, value=key)
                for key, (label, *_) in XP_RATES.items()
            ],
            row=0,
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        if not await _may_change(interaction):
            return
        values = XP_RATES[self.values[0]][1:]
        await _prepare(
            interaction,
            "xp",
            [("xp", name, value) for name, value in zip(XP_NAMES, values, strict=True)],
        )


class _XpView(BaseView):
    def __init__(self, author: discord.Member | discord.User) -> None:
        super().__init__(author, public=False, timeout=300)
        self.add_item(_XpSelect())


async def _xp_embed(guild: discord.Guild) -> discord.Embed:
    from services.xp_helpers import _guild_xp_settings

    low, high, cooldown = await _guild_xp_settings(guild.id)
    return _embed(
        "🏅 XP speed",
        "Members earn XP as they chat. Role rewards are in **Auto roles**.",
        f"{low}–{high} XP, once per {cooldown} seconds",
    )


# -- log activity ------------------------------------------------------------


class _LogSelect(discord.ui.Select):
    def __init__(self) -> None:
        super().__init__(
            placeholder="What should the activity log record?",
            min_values=0,
            max_values=len(LOG_ACTIVITY),
            options=[
                discord.SelectOption(label=label, value=key)
                for key, label in LOG_ACTIVITY
            ],
            row=0,
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        if not await _may_change(interaction):
            return
        changes = [("logging", key, key in self.values) for key, _ in LOG_ACTIVITY]
        await _prepare(
            interaction, "log_activity", [*changes, ("logging", "enabled", True)]
        )


class _LogView(BaseView):
    def __init__(self, author: discord.Member | discord.User) -> None:
        super().__init__(author, public=False, timeout=300)
        self.add_item(_LogSelect())


async def _log_embed(guild: discord.Guild) -> discord.Embed:
    from services.settings_resolution import resolve_setting

    on = []
    for key, label in LOG_ACTIVITY:
        found = await resolve_setting(guild.id, "logging", key)
        if str(getattr(found, "value", "")).lower() in ("true", "1"):
            on.append(label)
    return _embed(
        "🗒️ What to log",
        "Tick everything staff should be able to look back at. "
        "Pick the log channel in **Channels & log routing**.",
        ", ".join(on) or "Nothing selected",
    )


# -- command channels --------------------------------------------------------


async def _save_commands(
    interaction: discord.Interaction, mode: str, channel_ids: list[int] | None
) -> None:
    from services.command_access_service import set_policy

    try:
        await set_policy(
            guild_id=interaction.guild_id,
            mode=mode,
            channel_ids=channel_ids,
            actor_id=interaction.user.id,
        )
    except Exception:
        logger.exception("basics: command access save failed")
        await safe_followup(
            interaction,
            "I couldn't save where commands work. Try again.",
            ephemeral=True,
        )
        return
    await safe_followup(interaction, f"Saved: {_CMD_MODES[mode]}.", ephemeral=True)


class _CommandModeSelect(discord.ui.Select):
    def __init__(self) -> None:
        super().__init__(
            placeholder="Where can people use commands?",
            options=[
                discord.SelectOption(label=_CMD_MODES[mode], value=mode)
                for mode in ("all_channels", "disabled_except_bootstrap")
            ],
            row=0,
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        if await _may_change(interaction):
            await _save_commands(interaction, self.values[0], None)


class _CommandChannelSelect(discord.ui.ChannelSelect):
    def __init__(self) -> None:
        super().__init__(
            placeholder="Or: only in these channels",
            channel_types=[discord.ChannelType.text],
            max_values=25,
            row=1,
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        if await _may_change(interaction):
            await _save_commands(
                interaction, "selected_channels", [c.id for c in self.values]
            )


class _CommandView(BaseView):
    def __init__(self, author: discord.Member | discord.User) -> None:
        super().__init__(author, public=False, timeout=300)
        self.add_item(_CommandModeSelect())
        self.add_item(_CommandChannelSelect())


async def _command_embed(guild: discord.Guild) -> discord.Embed:
    from services.command_access_service import get_policy_snapshot

    policy = await get_policy_snapshot(guild.id)
    now = _CMD_MODES.get(policy.mode, policy.mode)
    if policy.mode == "selected_channels":
        now += ": " + ", ".join(f"<#{cid}>" for cid in sorted(policy.allowed_channels))
    return _embed(
        "🚪 Where can people use commands?",
        "**This step saves as soon as you pick.** Admins always keep access.",
        now,
    )


# -- registration ------------------------------------------------------------


@dataclass(frozen=True)
class _Step:
    slug: str
    label: str
    emoji: str
    order: int
    depths: frozenset[str]
    skipped: str
    embed: Callable[[discord.Guild], Awaitable[discord.Embed]]
    view: Callable[[discord.Member | discord.User, discord.Guild], BaseView]
    recommended: Callable[[discord.Guild], Awaitable[list[SetupOperation]]] | None = (
        None
    )


_STEPS = (
    _Step(
        "server_type",
        "Server type",
        "✨",
        10,
        _ALL,
        "No starter set. Every setting stays as it is.",
        _server_type_embed,
        lambda author, _: _ServerTypeView(author),
    ),
    _Step(
        "welcome",
        "Greet new members",
        "👋",
        30,
        _ALL,
        "Greetings stay as they are.",
        _welcome_embed,
        _WelcomeView,
    ),
    _Step(
        "staff",
        "Your staff",
        "🔨",
        32,
        _ALL,
        "Only people with Discord's own moderation permissions can moderate.",
        _staff_embed,
        _StaffView,
    ),
    _Step(
        "spam",
        "Block spam and bad links",
        "🧹",
        35,
        _ALL,
        "Spam protection stays as it is.",
        _spam_embed,
        lambda author, _: _SpamView(author),
        _recommended_spam,
    ),
    _Step(
        "log_activity",
        "What to log",
        "🗒️",
        46,
        _ALL,
        "Activity logging stays as it is.",
        _log_embed,
        lambda author, _: _LogView(author),
    ),
    _Step(
        "xp",
        "XP speed",
        "🏅",
        54,
        _LONGER,
        "Members keep earning XP at the current speed.",
        _xp_embed,
        lambda author, _: _XpView(author),
    ),
    _Step(
        "command_access",
        "Command channels",
        "🚪",
        75,
        _LONGER,
        "Commands keep working where they work now.",
        _command_embed,
        lambda author, _: _CommandView(author),
    ),
)


_ABOUT = {
    "server_type": "Pick the closest match and I prepare sensible defaults.",
    "welcome": "Say hello to people who join, and give them a first role.",
    "staff": "Which role may warn and remove people?",
    "spam": "What should I remove by myself?",
    "log_activity": "What should staff be able to look back at?",
    "xp": "How fast should members level up by chatting?",
    "command_access": "Where may members use commands?",
}
_PICKERS: dict[str, Callable[[], discord.ui.Select | discord.ui.RoleSelect]] = {
    "server_type": _ServerTypeSelect,
    "staff": _StaffSelect,
    "log_activity": _LogSelect,
    "xp": _XpSelect,
}


def _register(step: _Step) -> None:
    async def customize(interaction: discord.Interaction, hub: object) -> None:
        del hub
        if not await safe_defer(interaction, ephemeral=True, thinking=True):
            return
        guild = interaction.guild
        await safe_followup(
            interaction,
            embed=await step.embed(guild),
            view=step.view(interaction.user, guild),
            ephemeral=True,
        )

    async def detail_embed(
        guild: discord.Guild, *, session: object = None, draft_rows: list | None = None
    ) -> discord.Embed:
        del session
        embed = await step.embed(guild)
        ready = [row for row in draft_rows or [] if row.section_slug == step.slug]
        if ready:
            embed.set_footer(text=f"{len(ready)} change(s) ready, not applied yet")
        return embed

    def detail_view(
        author: discord.Member | discord.User,
        *,
        section: SetupSection,
        guild: discord.Guild,
        session: object = None,
    ) -> BaseView:
        del section, session
        return step.view(author, guild)

    REGISTRY.register(
        SetupSection(
            slug=step.slug,
            label=step.label,
            emoji=step.emoji,
            style=discord.ButtonStyle.secondary,
            run=customize,
            customize=customize,
            order=step.order,
            depths=step.depths,
            description_if_skipped=step.skipped,
            recommended_ops_builder=step.recommended,
            detail_embed_builder=detail_embed,
            detail_view_builder=detail_view,
            about=_ABOUT[step.slug],
            picker=_PICKERS.get(step.slug),
        )
    )


for _step in _STEPS:
    _register(_step)
