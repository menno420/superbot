"""AI Platform persistent panel — Module 2 of the AI/BTD6 plan.

Pattern B placement per ``docs/architecture.md`` §"PersistentView
placement": the view lives in ``views/ai/`` so the cog file stays
small. Importing this module triggers the ``@register`` decorator
on :class:`AIPanelView` so the persistent-view registry sees the
``ai`` subsystem before ``on_ready`` runs ``restore_anchors``.

Custom_ids use the ``ai:<action>`` prefix. ``AICog.cog_load``
registers :func:`handle_ai_interaction` with
:mod:`core.runtime.interaction_router` so the router does not log
"Unhandled interaction prefix 'ai'" warnings when a button is
clicked. The View's own ``@discord.ui.button`` callbacks remain the
primary dispatcher for ``PersistentView`` buttons; the router
handler is a safety net that bails immediately when
``interaction.response.is_done()`` is true.
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any

import discord

import config
from core.runtime.persistent_views import PersistentView, register

logger = logging.getLogger("bot.views.ai.panel")

_PANEL_COLOR = discord.Color.blurple()

AI_ROUTER_PREFIX = "ai"


def _relative_time(ts: datetime, *, now: datetime | None = None) -> str:
    """Format ``ts`` as a relative-time string like ``"2m ago"``.

    Returns ``"in the future"`` if ``ts`` is later than ``now``; the
    audit table writes ``created_at`` server-side so this should not
    happen in practice, but the renderer must not raise on clock skew.
    """
    reference = now or datetime.now(timezone.utc)
    if ts.tzinfo is None:
        ts = ts.replace(tzinfo=timezone.utc)
    delta = (reference - ts).total_seconds()
    if delta < 0:
        return "in the future"
    if delta < 60:
        return f"{int(delta)}s ago"
    if delta < 3600:
        return f"{int(delta // 60)}m ago"
    if delta < 86400:
        return f"{int(delta // 3600)}h ago"
    return f"{int(delta // 86400)}d ago"


def _format_audit_row(row: dict) -> str:
    """Format one ``ai_decision_audit`` row for the why-no-response embed.

    Includes relative timestamp, decision, reason_code, task, route,
    channel link, user mention, provider, model. No raw message content
    is rendered (the audit table does not store any).
    """
    created_at = row.get("created_at")
    when = _relative_time(created_at) if isinstance(created_at, datetime) else "—"
    wait = (
        " ⏳ Wait before asking again."
        if row["reason_code"] == "cooldown_active"
        else ""
    )
    return (
        f"`{when:<8}` · `{row['decision']:<8}` · `{row['reason_code']}`{wait} · "
        f"task={row.get('task') or '—'} · route={row.get('route') or '—'} · "
        f"<#{row['channel_id']}> · <@{row['user_id']}> · "
        f"provider={row.get('provider') or '—'} model={row.get('model') or '—'}"
    )


def build_denials_embed(rows: list[dict]) -> discord.Embed:
    """Keep complete audit rows within the private Discord description."""
    lines: list[str] = []
    oldest = None
    for row in rows:
        if row["decision"] not in ("denied", "skipped", "errored", "degraded"):
            continue
        line = _format_audit_row(row)[:4096]
        if len(lines) == 25 or len("\n".join([*lines, line])) > 4096:
            break
        lines.append(line)
        oldest = row.get("created_at")
    if not lines:
        return discord.Embed(description="No recent denials or skips for this guild.")
    embed = discord.Embed(
        title="AI — why no response",
        description="\n".join(lines),
        color=discord.Color.orange(),
    )
    footer = f"Showing {len(lines)} most recent"
    if isinstance(oldest, datetime):
        footer += f" · oldest {oldest.isoformat()}"
    embed.set_footer(text=footer)
    return embed


async def send_admin_snapshot(
    interaction: discord.Interaction,
    embed: discord.Embed,
    view: discord.ui.View | None = None,
) -> None:
    """The command check predates any policy, readiness or audit queries."""
    from core.runtime.guild_resources import resolve_member
    from core.runtime.permission_checks import member_has_admin_or_owner

    guild = interaction.guild
    member = resolve_member(guild, interaction.user.id) if guild else None
    if member is None or not member_has_admin_or_owner(member):
        await interaction.response.send_message(
            "Could not verify access. Run the command again.", ephemeral=True
        )
        return
    if view is None:
        await interaction.response.send_message(embed=embed, ephemeral=True)
    else:
        await interaction.response.send_message(embed=embed, view=view, ephemeral=True)


def build_ai_panel_embed(snapshot: Any = None) -> discord.Embed:
    """Summarise the server policy separately from bot-wide availability."""
    from services.ai_behavior_profile_service import style_name

    embed = discord.Embed(
        title="AI answers",
        description=(
            f"`{config.PREFIX}ai` opens settings. Use **/help → Find something** to search privately.\n"
            f"Missing a reply? Try `{config.PREFIX}ai readiness` or `{config.PREFIX}ai why-no-response`."
        ),
        color=_PANEL_COLOR,
    )
    if snapshot is None or snapshot.policy.read_failed:
        embed.add_field(
            name="Server settings unavailable",
            value="Refresh to try again. No settings have changed.",
            inline=False,
        )
        return embed
    policy = snapshot.policy
    if not policy.enabled:
        mode = "Off across this server"
    elif not policy.natural_language_enabled:
        mode = "On · Only in selected places"
    elif policy.mention_only:
        mode = "On · When mentioned"
    else:
        mode = "On · Every message"
    if not snapshot.provider.enabled:
        mode += "\nThe bot-wide AI service is off."
    elif snapshot.provider.degraded:
        mode += "\nThe AI service is having trouble."
    embed.add_field(name="Server default", value=mode, inline=False)
    if policy.enabled is not None:
        wait = policy.cooldown_seconds
        delay = (
            "Wait unavailable"
            if wait is None
            else f"{wait} seconds between answers"
            if wait
            else "No chat wait"
        )
        embed.add_field(
            name="Member access",
            value=(
                f"Level {policy.minimum_level_default} · {delay} per member.\n"
                "Admins skip the level check. Role rules can change access. ⏳ means try again after the wait."
            ),
            inline=False,
        )
    else:
        from core.runtime.subsystem_schema import get_schema

        schema = get_schema("ai")
        if schema:
            wait_spec = next(
                (s for s in schema.settings if s.name == "ai_cooldown_seconds"), None
            )
            if wait_spec:
                embed.add_field(
                    name="Standard chat wait",
                    value=f"{wait_spec.default} seconds per member. Choose Chat wait to change it.",
                    inline=False,
                )
    if not policy.counts_failed:
        embed.add_field(
            name="Saved rules",
            value=(
                f"Channels · {policy.channel_override_count}   Categories · {policy.category_override_count}   Roles · {policy.role_override_count}\n"
                "Channel choices take priority over category and server defaults. Turning AI off stops all replies."
            ),
            inline=False,
        )
    profile = snapshot.instruction
    style = (
        style_name(profile.profile_name)
        if profile.profile_name
        else ("Unavailable" if profile.profile_id else "Standard")
    )
    embed.add_field(name="Server personality", value=style)
    embed.add_field(
        name="Picture understanding", value="Allowed" if policy.see_images else "Off"
    )
    embed.set_footer(
        text="Server replies also controls pictures. For your image allowance use /imagine usage."
    )
    return embed


def _panel_view(*, advanced: bool = False, owner: bool = False) -> AIPanelView:
    view = AIPanelView()
    show = (
        {
            "refresh",
            "settings",
            "diagnostics",
            "providers",
            "routing",
            "tools",
            "image_quick",
            "image_quality",
        }
        if advanced
        else {"server", "policy", "behavior", "wait", "advanced", "refresh"}
    )
    if owner:
        show.update(("usage", "image_budget"))
    for item in list(view.children):
        key = getattr(item, "custom_id", "") or ""
        if key.startswith("ai:") and key[3:] not in show:
            view.remove_item(item)
    if advanced:
        view.refresh_btn.label = "AI home"
    else:
        for index, button in enumerate(
            (
                view.server_btn,
                view.policy_btn,
                view.behavior_btn,
                view.wait_btn,
                view.advanced_btn,
                view.refresh_btn,
            )
        ):
            view.remove_item(button)
            button.row = index // 3
            view.add_item(button)
    return view


async def ai_home(
    interaction: discord.Interaction,
) -> tuple[discord.Embed, AIPanelView]:
    from views.base import interaction_is_admin

    if not interaction_is_admin(interaction):
        denied = _panel_view()
        denied.clear_items()
        return discord.Embed(
            description="Only administrators can review AI settings."
        ), denied
    from services.ai_config_projection_service import build_home_snapshot

    snapshot = (
        await build_home_snapshot(interaction.guild_id)
        if interaction.guild_id
        else None
    )
    return build_ai_panel_embed(snapshot), _panel_view(
        owner=config.is_platform_owner(interaction.user.id)
    )


async def _extra_page(interaction: discord.Interaction, action: str) -> None:
    if action == "wait":
        from core.runtime.subsystem_schema import get_schema
        from views.ai.policy.where import server_decision
        from views.settings.edit_number_presets import NumericPresetsView

        schema = get_schema("ai")
        if not schema or not interaction.guild_id:
            await interaction.response.send_message(
                "Reopen AI settings inside a server.", ephemeral=True
            )
            return
        spec = next(s for s in schema.settings if s.name == "ai_cooldown_seconds")
        wait = (await server_decision(interaction.guild_id)).effective_cooldown
        await interaction.response.send_message(
            f"Server wait · **{wait}s** per member (default {spec.default}s). 0 removes the wait. "
            "Channel and category exceptions stay in place. Refresh AI home after saving.",
            view=NumericPresetsView(
                subsystem="ai",
                setting_name=spec.name,
                value_type=spec.value_type,
                current_value=wait,
                default_value=spec.default,
                presets=spec.presets,
            ),
            ephemeral=True,
        )
        return
    if action == "refresh":
        embed, view = await ai_home(interaction)
    else:
        embed = discord.Embed(
            title="Advanced AI settings",
            description=(
                "**Settings** includes levels, memory and server defaults. **Tools** controls available tools.\n"
                "**Diagnostics**, **Providers** and **Routing** show technical details.\n"
                "Quick and Quality create pictures under the usual image limits."
            ),
            color=_PANEL_COLOR,
        )
        view = _panel_view(
            advanced=True, owner=config.is_platform_owner(interaction.user.id)
        )
    if not interaction.response.is_done():
        await interaction.response.edit_message(embed=embed, view=view)


async def _panel_access(interaction: discord.Interaction) -> bool:
    # Canonical admin gate — honours the platform owner (config.BOT_OWNER_USER_ID).
    from views.base import interaction_is_admin

    if not interaction_is_admin(interaction):
        await interaction.response.send_message(
            "❌ You need the Administrator permission to use the AI panel.",
            ephemeral=True,
        )
        return False
    # A shared public post must not edit a channel with policy details; the
    # caller's own menu may, unless the server hides menus.
    from views.private_panel import is_own_chat_panel

    if getattr(
        getattr(getattr(interaction, "message", None), "flags", None),
        "ephemeral",
        None,
    ) is False and not await is_own_chat_panel(interaction):
        await interaction.response.send_message(
            "Open a new panel with `!ai`.", ephemeral=True
        )
        return False
    return True


@register
class AIPanelView(PersistentView):
    """Persistent AI Platform panel — administrator-only.

    Diagnostics are read-only; image buttons open a prompt modal and
    share the slash command's admission and generation pipeline.
    """

    SUBSYSTEM = "ai"

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        return await _panel_access(interaction)

    @discord.ui.button(
        label="Refresh",
        style=discord.ButtonStyle.secondary,
        row=0,
        custom_id="ai:refresh",
    )
    async def refresh_btn(
        self,
        interaction: discord.Interaction,
        _: discord.ui.Button,
    ) -> None:
        await _extra_page(interaction, "refresh")

    @discord.ui.button(label="Advanced", row=2, custom_id="ai:advanced")
    async def advanced_btn(
        self, interaction: discord.Interaction, _: discord.ui.Button
    ) -> None:
        await _extra_page(interaction, "advanced")

    @discord.ui.button(label="Chat wait", row=3, custom_id="ai:wait")
    async def wait_btn(
        self, interaction: discord.Interaction, _: discord.ui.Button
    ) -> None:
        await _extra_page(interaction, "wait")

    @discord.ui.button(
        label="Diagnostics",
        style=discord.ButtonStyle.primary,
        row=0,
        custom_id="ai:diagnostics",
    )
    async def diagnostics_btn(
        self,
        interaction: discord.Interaction,
        _: discord.ui.Button,
    ) -> None:
        embed = _embed_for_ai_panel_action("diagnostics")
        await interaction.response.edit_message(embed=embed, view=self)

    @discord.ui.button(
        label="Providers",
        style=discord.ButtonStyle.primary,
        row=0,
        custom_id="ai:providers",
    )
    async def providers_btn(
        self,
        interaction: discord.Interaction,
        _: discord.ui.Button,
    ) -> None:
        embed = _embed_for_ai_panel_action("providers")
        await interaction.response.edit_message(embed=embed, view=self)

    @discord.ui.button(
        label="Routing",
        style=discord.ButtonStyle.primary,
        row=0,
        custom_id="ai:routing",
    )
    async def routing_btn(
        self,
        interaction: discord.Interaction,
        _: discord.ui.Button,
    ) -> None:
        embed = _embed_for_ai_panel_action("routing")
        await interaction.response.edit_message(embed=embed, view=self)

    @discord.ui.button(
        label="Server replies",
        style=discord.ButtonStyle.success,
        row=1,
        custom_id="ai:server",
    )
    async def server_btn(
        self,
        interaction: discord.Interaction,
        _: discord.ui.Button,
    ) -> None:
        await _open_server_switch(interaction)

    @discord.ui.button(
        label="Settings",
        style=discord.ButtonStyle.success,
        row=1,
        custom_id="ai:settings",
    )
    async def settings_btn(
        self,
        interaction: discord.Interaction,
        _: discord.ui.Button,
    ) -> None:
        # M1: open the AI subsystem settings panel in place.
        # Settings is the only action that requires an async call —
        # _embed_for_ai_panel_action handles the four sync actions; this
        # branch is special-cased here and in handle_ai_interaction below.
        from cogs.ai_cog import _build_ai_settings_panel

        embed, view = await _build_ai_settings_panel(
            interaction.user,
            interaction.guild_id,
        )
        await interaction.response.edit_message(embed=embed, view=view)

    @discord.ui.button(
        label="Places & permissions",
        style=discord.ButtonStyle.success,
        row=1,
        custom_id="ai:policy",
    )
    async def policy_btn(
        self,
        interaction: discord.Interaction,
        _: discord.ui.Button,
    ) -> None:
        # In-place navigation (AI nav plan PR 1): swap the anchor message
        # to the policy chooser *page* instead of opening a new ephemeral.
        # The chooser dispatches each scope (channel / category / role /
        # list) on the same anchor; writes flow through
        # ``services.ai_policy_mutation`` from inside those scope views.
        from views.ai.policy.chooser import (
            PolicyChooserView,
            build_chooser_embed,
        )

        await interaction.response.edit_message(
            embed=build_chooser_embed(),
            view=PolicyChooserView(),
        )

    @discord.ui.button(
        label="Personality",
        style=discord.ButtonStyle.success,
        row=1,
        custom_id="ai:behavior",
    )
    async def behavior_btn(
        self,
        interaction: discord.Interaction,
        _: discord.ui.Button,
    ) -> None:
        # In-place navigation (AI nav plan PR 1): swap the anchor to the
        # usability-first Behavior chooser page. Bind presets without
        # learning the raw policy knobs.
        from views.ai.behavior import (
            BehaviorChooserView,
            build_behavior_embed,
        )

        await interaction.response.edit_message(
            embed=build_behavior_embed(),
            view=BehaviorChooserView(),
        )

    @discord.ui.button(
        label="Tools",
        style=discord.ButtonStyle.success,
        row=1,
        custom_id="ai:tools",
    )
    async def tools_btn(
        self,
        interaction: discord.Interaction,
        _: discord.ui.Button,
    ) -> None:
        # In-place navigation (AI nav plan PR 1): swap the anchor to the
        # Tools & Workflows chooser page (orchestration profiles).
        # Reads the snapshot best-effort so the chooser shows the current
        # guild-default profile + override counts; writes flow through
        # services.ai_orchestration_mutation from inside the scope views.
        from views.ai.tools import ToolsChooserView, build_tools_embed

        snapshot = await _best_effort_ai_snapshot(interaction.guild_id)
        if interaction.response.is_done():
            return
        await interaction.response.edit_message(
            embed=build_tools_embed(snapshot),
            view=ToolsChooserView(),
        )

    @discord.ui.button(
        label="Quick image",
        style=discord.ButtonStyle.primary,
        row=2,
        custom_id="ai:image_quick",
    )
    async def image_quick_btn(
        self,
        interaction: discord.Interaction,
        _: discord.ui.Button,
    ) -> None:
        await _open_image_prompt(interaction, "quick")

    @discord.ui.button(
        label="Quality image",
        style=discord.ButtonStyle.primary,
        row=2,
        custom_id="ai:image_quality",
    )
    async def image_quality_btn(
        self,
        interaction: discord.Interaction,
        _: discord.ui.Button,
    ) -> None:
        await _open_image_prompt(interaction, "quality")

    @discord.ui.button(
        label="Usage", style=discord.ButtonStyle.primary, row=2, custom_id="ai:usage"
    )
    async def usage_btn(
        self, interaction: discord.Interaction, _: discord.ui.Button
    ) -> None:
        from views.ai.usage import open_usage

        await open_usage(interaction)

    @discord.ui.button(
        label="Image budget",
        style=discord.ButtonStyle.secondary,
        row=2,
        custom_id="ai:image_budget",
    )
    async def image_budget_btn(
        self,
        interaction: discord.Interaction,
        _: discord.ui.Button,
    ) -> None:
        # Bot-wide numbers: the page itself lets only the platform owner in.
        from views.ai.image_budget import open_image_budget

        await open_image_budget(interaction)


async def _open_image_prompt(interaction: discord.Interaction, profile: str) -> None:
    from services.ai_gateway import ImageProfile
    from views.ai.image_generation import open_prompt

    await open_prompt(interaction, ImageProfile(profile))


# ---------------------------------------------------------------------------
# Shared dispatch + interaction-router handler
# ---------------------------------------------------------------------------


async def _best_effort_ai_snapshot(guild_id: int | None) -> Any:
    """Build the AI config snapshot for ``guild_id``, or ``None`` on failure.

    Used to show the current orchestration profile in the Tools & Workflows
    chooser. Best-effort: the chooser renders its static intro without it.
    """
    if guild_id is None:
        return None
    try:
        from services import ai_config_projection_service

        return await ai_config_projection_service.build_snapshot(guild_id)
    except Exception:
        logger.debug(
            "ai panel: snapshot build failed for guild=%s",
            guild_id,
            exc_info=True,
        )
        return None


async def _open_server_switch(interaction: discord.Interaction) -> None:
    """The one page that turns AI replies on or off for this server."""
    from views.settings.destinations import DestinationError, open_destination

    try:
        embed, view = await open_destination(interaction, "hub:ai_server")
    except DestinationError as exc:
        await interaction.response.send_message(str(exc), ephemeral=True)
        return
    await interaction.response.edit_message(embed=embed, view=view)


def _embed_for_ai_panel_action(action: str) -> discord.Embed | None:
    """Single source of truth for sync AI panel action → embed mapping.

    Returns the embed for refresh / diagnostics / providers / routing.
    Returns ``None`` for "settings" (async, special-cased by callers) and
    for unknown actions. Callers decide which ``view`` to attach (the
    View buttons reuse ``self``; the router handler creates a fresh
    ``AIPanelView()``).
    """
    if action == "refresh":
        return build_ai_panel_embed()
    # Lazy imports keep this module importable from cogs.ai_cog without
    # introducing a circular dependency at module load time.
    if action == "diagnostics":
        from cogs.ai_cog import build_diagnostics_embed

        return build_diagnostics_embed()
    if action == "providers":
        from cogs.ai_cog import build_providers_embed

        return build_providers_embed()
    if action == "routing":
        from cogs.ai_cog import build_routing_embed

        return build_routing_embed()
    return None


async def handle_ai_interaction(
    interaction: discord.Interaction,
    action: str,
    session: Any,
    request_id: str,
) -> None:
    """Interaction-router handler for prefix ``"ai"``.

    ``AIPanelView`` (PersistentView) is the primary dispatcher — its
    button callbacks run concurrently with this handler and usually win
    the race.  This handler is the post-restart fallback for when the
    view is not alive in memory.  All response calls are wrapped in
    try/except so a concurrent view response never surfaces as an ERROR.
    """
    if interaction.response.is_done():
        return

    try:
        if not await _panel_access(interaction):
            return
        if action in {"advanced", "refresh", "wait"}:
            await _extra_page(interaction, action)
            return
        if action == "settings":
            from cogs.ai_cog import _build_ai_settings_panel

            embed, view = await _build_ai_settings_panel(
                interaction.user,
                interaction.guild_id,
            )
            # Re-check after the async call — the view may have responded
            # while _build_ai_settings_panel was awaited.
            if interaction.response.is_done():
                return
            await interaction.response.edit_message(embed=embed, view=view)
            return

        if action == "server":
            await _open_server_switch(interaction)
            return

        if action == "policy":
            from views.ai.policy.chooser import (
                PolicyChooserView,
                build_chooser_embed,
            )

            # Post-restart fallback: the in-memory view is gone but the
            # anchor message persists, so navigate it in place (matching
            # the live button path) rather than spawning a new ephemeral.
            await interaction.response.edit_message(
                embed=build_chooser_embed(),
                view=PolicyChooserView(),
            )
            return

        if action == "behavior":
            from views.ai.behavior import (
                BehaviorChooserView,
                build_behavior_embed,
            )

            await interaction.response.edit_message(
                embed=build_behavior_embed(),
                view=BehaviorChooserView(),
            )
            return

        if action == "tools":
            from views.ai.tools import ToolsChooserView, build_tools_embed

            snapshot = await _best_effort_ai_snapshot(interaction.guild_id)
            if interaction.response.is_done():
                return
            await interaction.response.edit_message(
                embed=build_tools_embed(snapshot),
                view=ToolsChooserView(),
            )
            return

        if action in {"image_quick", "image_quality"}:
            await _open_image_prompt(interaction, action.removeprefix("image_"))
            return

        if action == "usage":
            from views.ai.usage import open_usage

            await open_usage(interaction)
            return

        if action == "image_budget":
            from views.ai.image_budget import open_image_budget

            await open_image_budget(interaction)
            return

        embed = _embed_for_ai_panel_action(action)
        if embed is None:
            await interaction.response.send_message(
                f"❌ Unknown AI panel action: {action!r}",
                ephemeral=True,
            )
            return
        await interaction.response.edit_message(
            embed=embed,
            view=_panel_view(
                advanced=True, owner=config.is_platform_owner(interaction.user.id)
            ),
        )

    except discord.InteractionResponded:
        pass  # View beat us to it — normal race on PersistentView buttons.
    except discord.HTTPException as exc:
        if exc.code != 40060:  # 40060 = already_acknowledged, same race
            raise


__all__ = [
    "AI_ROUTER_PREFIX",
    "AIPanelView",
    "build_ai_panel_embed",
    "handle_ai_interaction",
]
