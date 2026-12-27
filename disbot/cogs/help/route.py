"""Help route model + resolver (shared by typed Help and the dropdown).

Both the ``!help <name>`` command and the Help dropdown call
:func:`resolve_route` so the same name produces the same destination
regardless of entry point. The opener is :func:`open_route` in this
module; the cog wires it into the two entry points.

Routes have four kinds:

- ``hub``       — open a mother-hub panel via the host cog's
                  ``build_help_menu_view`` (or the override named in
                  :data:`HUB_PANEL_BUILDERS`).
- ``subsystem`` — open a subsystem panel via ``build_help_menu_view``
                  with a command-list embed fallback when the hook is
                  missing or raises.
- ``command``   — render a single-command help embed.
- ``unknown``   — render the "not found" fallback embed.

HLP-2 (Batch 6): :func:`open_route` consumes the
:class:`services.help_projection.HelpProjection` seam, so a typed/selected
target the projection hides (governance-hidden subsystem/hub, hidden or
disabled command) renders the same not-found fallback the unknown route
uses — discoverability and the Home/Advanced surfaces can no longer
disagree about what exists. Lock states (``routed_off`` /
``command_locked``) deliberately stay routable: Help advertises locked
features; execution stays denied by the owning policy.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any, Literal

import discord
from discord.ext import commands

from services.help_projection import HelpProjection, is_command_displayable
from utils.command_texts import command_text, has_text
from utils.hub_registry import HUBS, get_hub
from utils.subsystem_registry import SUBSYSTEMS
from utils.ui_constants import UTILITY_COLOR

logger = logging.getLogger("bot")

# Hub aliases beyond the registered key / display_name / entry_command.
# Keep this small — it's a typed-name shorthand, not a second registry.
# ``platform`` opens the consolidated Server & Admin section (help-menu
# regrouping, PR #1290), where the Platform view lives as a child surface —
# Diagnostics/Platform is no longer its own top-level hub.
HUB_ALIAS_OVERRIDES: dict[str, str] = {
    "mod": "moderation",
    "platform": "admin",
}

# Subsystem aliases that resolve a typed name straight to a subsystem panel
# (the subsystem route uses ``build_help_menu_view``). After the help-menu
# regrouping (PR #1290) Settings, Diagnostics, and Server Management are
# children of the Server & Admin hub, not top-level hubs, so their typed
# shorthands resolve here. ``diagnostics`` / ``diag`` open the Diagnostics Hub;
# ``servermanagement`` opens the Server Management hub.
#
# PR 3 (RPS rename) also registers ``rps`` and ``rock paper scissors``
# here so they open the Rock Paper Scissors subsystem panel rather
# than the ``!rps`` command's single-command help embed (which
# ``bot.get_command("rps")`` would otherwise resolve to via the
# fallthrough command branch).
SUBSYSTEM_ALIAS_OVERRIDES: dict[str, str] = {
    "diagnostics": "diagnostic",
    "diag": "diagnostic",
    "servermanagement": "server_management",
    "server management": "server_management",
    "rps": "rps_tournament",
    "rock paper scissors": "rps_tournament",
}

# Hubs whose dedicated Help builder is NOT ``build_help_menu_view``.
# Currently empty: the one historical entry (Diagnostics/Platform) was dropped
# when Diagnostics stopped being a top-level hub (help-menu regrouping, PR
# #1290). The Platform view is now reached via the Server & Admin panel's
# Platform button. Keep this dict (the help route + a re-export read it) so a
# future top-level hub with a non-standard builder can register here again.
HUB_PANEL_BUILDERS: dict[str, str] = {}


@dataclass(frozen=True)
class HelpRoute:
    """Resolved Help destination. ``target`` meaning depends on ``kind``.

    - ``hub``       → hub key from :data:`utils.hub_registry.HUBS`.
    - ``subsystem`` → subsystem key from :data:`SUBSYSTEMS`.
    - ``command``   → canonical command name (after alias resolution).
    - ``advanced`` / ``unknown`` → ``None``.
    """

    key: str
    kind: Literal["hub", "subsystem", "command", "unknown"]
    target: str | None = None


def reply_restriction(
    guild: discord.Guild | None,
    channel: Any,
    app_permissions: discord.Permissions | None,
    *,
    thread: bool,
) -> str | None:
    """Use the actual reply destination even when private Help ignores routing scope."""
    from services.setup_permission_guide import PERMISSIONS

    if not guild:
        return None
    flag = "send_messages_in_threads" if thread else "send_messages"
    denied = getattr(app_permissions, flag, None) is False
    if (
        not denied
        and channel is not None
        and getattr(guild, "me", None)
        and hasattr(channel, "permissions_for")
    ):
        try:
            denied = getattr(channel.permissions_for(guild.me), flag, None) is False
        except discord.ClientException:  # Thread parent missing from cache.
            pass
    if not denied:
        return None
    return (
        f"SuperBot needs **{PERMISSIONS[flag].name}** to reply to text commands here. "
        "Open `/help` → **Find something** privately or try another channel."
    )


def restricted_description(cmd: commands.Command) -> str:
    """Keep the short explanation, omitting sentences with typed examples."""
    text = command_text(cmd, "!")
    return (
        ". ".join(part for part in text.split(". ") if "!" not in part)
        or "Open Help to find available options."
    )


@dataclass(frozen=True)
class HelpOpener:
    """Metadata-only adapter passed to ``build_help_menu_view`` hooks.

    Source-verified that every cog's hook reads only ``.user``, ``.guild``,
    ``.guild_id``, ``.client``, ``.channel`` (some via ``help_ctx_shim``,
    which exposes the same fields). Hooks that need ``.response``,
    ``.followup``, ``.data``, or the interaction lifecycle would raise on
    this adapter — :func:`open_route` catches those errors and falls
    back to the command-list embed so Help never crashes.

    ``HelpInteractionContext`` is an equally acceptable name; this stayed
    as ``HelpOpener`` only because it was shorter for callers.
    """

    user: discord.Member | discord.User
    guild: discord.Guild | None
    guild_id: int | None
    client: commands.Bot
    channel: discord.abc.Messageable | None
    restriction: str | None = None

    @classmethod
    def from_interaction(cls, interaction: discord.Interaction) -> HelpOpener:
        return cls(
            restriction=reply_restriction(
                interaction.guild,
                interaction.channel,
                getattr(interaction, "app_permissions", None),
                thread=isinstance(interaction.channel, discord.Thread),
            ),
            user=interaction.user,
            guild=interaction.guild,
            guild_id=interaction.guild_id,
            client=interaction.client,  # type: ignore[arg-type]
            channel=interaction.channel,  # type: ignore[arg-type]
        )

    @classmethod
    def from_ctx(cls, ctx: commands.Context) -> HelpOpener:
        return cls(
            user=ctx.author,
            guild=ctx.guild,
            guild_id=ctx.guild.id if ctx.guild else None,
            client=ctx.bot,
            channel=ctx.channel,
        )


# Discovery labels appended to help entries so operators can see at a glance how
# a command is surfaced.  Read-only over the command-surface classification; the
# default ``primary_entrypoint`` gets no label.
_DISCOVERY_LABELS: dict[str, str] = {
    "panel_action": "also a menu button",
    "power_user_shortcut": "typed-only",
    "internal_admin": "admin-only",
    "legacy_duplicate": "legacy",
    "deprecated": "deprecated",
}


def discovery_label(cmd: commands.Command) -> str:
    """Return a short discovery label for ``cmd`` (e.g. ``"also a menu button"``), or
    ``""`` for the default ``primary_entrypoint`` classification.

    Discovery-only: reads the command-surface classification via
    :func:`core.runtime.command_surface_ledger.classification_from_command_extras`.
    """
    from core.runtime.command_surface_ledger import classification_from_command_extras

    return _DISCOVERY_LABELS.get(classification_from_command_extras(cmd), "")


def build_single_command_embed(
    cmd: commands.Command,
    prefix: str,
    *,
    restriction: str | None = None,
) -> discord.Embed:
    """Render the single-command help embed used by ``!help <command>``."""
    if restriction:
        return discord.Embed(
            title=cmd.qualified_name,
            description=f"{restricted_description(cmd)}\n\n{restriction}",
            color=UTILITY_COLOR,
        )
    label = discovery_label(cmd)
    title_suffix = f"  ·  {label}" if label else ""
    embed = discord.Embed(
        title=f"`{prefix}{cmd.qualified_name}`{title_suffix}",
        description=command_text(cmd, prefix, details=True),
        color=UTILITY_COLOR,
    )
    if cmd.aliases:
        embed.add_field(
            name="Aliases",
            value=", ".join(f"`{a}`" for a in cmd.aliases),
        )
    sig = f" {cmd.signature}" if cmd.signature else ""
    embed.add_field(
        name="Usage",
        value=f"`{prefix}{cmd.qualified_name}{sig}`",
        inline=False,
    )
    return embed


def build_not_found_embed(name: str) -> discord.Embed:
    """Render the not-found fallback embed used when no route matches."""
    return discord.Embed(
        title="📚 Help",
        description=f"No command or category named `{name}` found.",
        color=UTILITY_COLOR,
    )


def resolve_route(name: str, *, bot: commands.Bot) -> HelpRoute:
    """Resolve a typed/selected name to a :class:`HelpRoute`.

    The resolver is the only place Help routing logic lives. Both the
    typed ``!help <name>`` command and the Help dropdown call this so the
    same name produces the same destination regardless of entry point.

    Priority:
      1. Subsystem alias overrides (``diagnostics`` / ``diag`` /
         ``servermanagement``) — resolve straight to the subsystem panel.
      2. Hub aliases (key / display_name / entry_command + a small
         shorthand table for ``mod`` and ``platform`` → Server & Admin).
      3. Subsystem key / display_name.
      4. Command name (after alias resolution).
      5. Unknown — caller renders the not-found fallback.
    """
    n = name.strip().lower()

    if n in {"guide", "guides", "cheatsheet"}:
        # Somebody looking for the guide wants to open it, not read about it.
        return HelpRoute(key=name, kind="unknown")

    if n in SUBSYSTEM_ALIAS_OVERRIDES:
        return HelpRoute(
            key=name,
            kind="subsystem",
            target=SUBSYSTEM_ALIAS_OVERRIDES[n],
        )

    if n in HUB_ALIAS_OVERRIDES:
        return HelpRoute(key=name, kind="hub", target=HUB_ALIAS_OVERRIDES[n])

    for hub in HUBS:
        entry = hub.entry_command.lstrip("!").lower()
        if n == hub.key.lower() or n == hub.display_name.lower() or n == entry:
            return HelpRoute(key=name, kind="hub", target=hub.key)

    for sname, meta in SUBSYSTEMS.items():
        if n == sname.lower() or n == meta.get("display_name", "").lower():
            return HelpRoute(key=name, kind="subsystem", target=sname)

    words = name.split()
    cmd = bot.get_command(" ".join(words))
    # discord.py returns a non-group command even with trailing words.
    # Let phrases like "rename a role" reach the filtered finder instead
    # of showing channel rename. Aliases preserve command depth.
    if cmd is not None and (len(words) == 1 or cmd.parent is not None):
        # The *qualified* name: ``ticket add`` must stay ``ticket add`` — the
        # bare ``add`` re-resolved to nothing, so "Use !help ticket add" (the
        # missing-argument hint) dead-ended in "No command … found".
        return HelpRoute(key=name, kind="command", target=cmd.qualified_name)

    return HelpRoute(key=name, kind="unknown")


async def open_route(
    route: HelpRoute,
    opener: HelpOpener,
    *,
    projection: HelpProjection,
    prefix: str = "!",
) -> tuple[discord.Embed, discord.ui.View | None]:
    """Build the ``(embed, view)`` pair for a resolved :class:`HelpRoute`.

    Returns ``view=None`` when the destination is an embed-only surface
    (single-command help, not-found fallback, command-list fallback for
    subsystems whose hook raised). The caller decides whether to send a
    new message or edit in place.

    ``projection`` is the audience's :class:`HelpProjection` — every
    destination is checked against it before opening, so a target the
    projection hides renders not-found exactly like a nonexistent name
    (no information leak about hidden surfaces).

    Imports of ``build_cog_embed`` and ``_cog_for_subsystem`` are
    function-local to avoid an import cycle with ``cogs.help_cog`` (where
    the cog and views live).
    """
    from cogs.help_cog import (
        _cog_for_subsystem,
        build_cog_embed,
    )
    from views.games.menu_picture import put_above

    if route.kind == "hub":
        if route.target is None:
            return build_not_found_embed(route.key), None
        hub = get_hub(route.target)
        if hub is None:
            return build_not_found_embed(route.key), None
        if not projection.is_hub_advertised(hub.key):
            return build_not_found_embed(route.key), None
        cog = _cog_for_subsystem(opener.client, hub.key)
        if cog is None:
            return build_not_found_embed(hub.display_name), None
        builder_name = HUB_PANEL_BUILDERS.get(hub.key, "build_help_menu_view")
        builder = getattr(cog, builder_name, None)
        if not callable(builder):
            return build_not_found_embed(hub.display_name), None
        try:
            embed, sub_view = await builder(opener)
        except Exception as exc:  # noqa: BLE001 — Help must never crash on hook
            logger.warning(
                "Help hub builder failed | hub=%r builder=%r: %s",
                hub.key,
                builder_name,
                exc,
                exc_info=True,
            )
            return build_not_found_embed(hub.display_name), None
        await put_above(sub_view, embed, hub.key, opener)
        return embed, sub_view

    if route.kind == "subsystem":
        if route.target is None:
            return build_not_found_embed(route.key), None
        if not projection.is_subsystem_advertised(route.target):
            return build_not_found_embed(route.key), None
        cog = _cog_for_subsystem(opener.client, route.target)
        if cog is None:
            return build_not_found_embed(route.key), None
        builder = getattr(cog, "build_help_menu_view", None)
        if callable(builder):
            try:
                embed, sub_view = await builder(opener)
                await put_above(sub_view, embed, route.target, opener)
                return embed, sub_view
            except Exception as exc:  # noqa: BLE001 — fall back to command list
                logger.warning(
                    "Help subsystem builder failed | subsystem=%r: %s",
                    route.target,
                    exc,
                    exc_info=True,
                )
        return build_cog_embed(
            cog,
            prefix,
            route.target,
            projection=projection,
            restriction=getattr(opener, "restriction", None),
        ), None

    if route.kind == "command":
        if route.target is None:
            return build_not_found_embed(route.key), None
        cmd = opener.client.get_command(route.target)
        if cmd is None:
            return build_not_found_embed(route.key), None
        # The lists leave out commands that a panel button also does (``!ban``,
        # ``!sell``), to stay short. Somebody who asks for one by name gets its
        # help: "Missing argument … Use `!help ban`" sends people here. Commands
        # without a public text (maintenance) and disabled ones stay unknown.
        public = cmd.enabled and has_text(cmd.qualified_name)
        if not public and not is_command_displayable(cmd):
            return build_not_found_embed(route.key), None
        return build_single_command_embed(
            cmd, prefix, restriction=getattr(opener, "restriction", None)
        ), None

    return build_not_found_embed(route.key), None
