"""Shared read-only AI gateway diagnostic embeds."""

from __future__ import annotations

import discord

from core.runtime.ai.contracts import AITask
from services import ai_diagnostics_service

# ---------------------------------------------------------------------------
# Embed builders — used by both the slash/prefix commands and the panel
# buttons. Centralised here so the panel and the explicit commands always
# render the same data.
# ---------------------------------------------------------------------------


def _yes(flag: object) -> str:
    return "yes" if flag else "no"


def build_status_embed() -> discord.Embed:
    """Compact status: enabled / default provider / last call outcome."""
    snap = ai_diagnostics_service.snapshot_for_cog()
    embed = discord.Embed(
        title="AI Gateway — Status",
        color=discord.Color.blurple(),
    )
    # Bot-wide gateway values, not this server's switches (2026-12-20 test).
    embed.add_field(name="AI available (bot-wide)", value=_yes(snap["enabled"]))
    embed.add_field(name="Bot-wide default", value=str(snap["default_provider"]))
    embed.add_field(name="Last call went to", value=str(snap["provider_active"]))
    embed.add_field(name="Requests", value=str(snap["requests_observed"]))
    embed.add_field(name="Failures", value=str(snap["failures_observed"]))
    embed.set_footer(text="This server's own AI settings decide replies: !ai readiness")
    return embed


def build_diagnostics_embed() -> discord.Embed:
    """Full diagnostics snapshot — every counter the gateway exposes."""
    snap = ai_diagnostics_service.snapshot_for_cog()
    embed = discord.Embed(
        title="AI Gateway — Diagnostics",
        color=discord.Color.blurple(),
    )
    for key, value in snap.items():
        embed.add_field(name=key.replace("_", " "), value=str(value), inline=True)
    return embed


def build_providers_embed() -> discord.Embed:
    """List of configured providers and which is active right now."""
    snap = ai_diagnostics_service.snapshot_for_cog()
    embed = discord.Embed(
        title="AI Gateway — Providers",
        description=(
            "Configured providers. The active provider is the one the "
            "gateway selected for the most recent request; the default "
            "provider is the env-driven choice for new requests."
        ),
        color=discord.Color.blurple(),
    )
    embed.add_field(name="Default", value=str(snap["default_provider"]))
    embed.add_field(name="Active (last call)", value=str(snap["provider_active"]))
    embed.add_field(name="Setup advisor", value=str(snap["setup_advisor_provider"]))
    return embed


_TIER_LABELS = (
    ("quick", "Quick: chat, help, games, video"),
    ("smart", "Smart: setup, analysis, story writing"),
    ("safety", "Safety: picture checks"),
)


def _tier_summary(rows: list[dict[str, object]]) -> str:
    """The tier's usual model, then only the tasks that differ from it."""
    targets: dict[tuple[object, object], list[str]] = {}
    for row in rows:
        targets.setdefault((row["provider"], row["model"]), []).append(str(row["task"]))
    usual = max(targets, key=lambda target: len(targets[target]))
    lines = [f"`{usual[0]}` · `{usual[1]}` ({len(targets[usual])} tasks)"]
    for target, tasks in targets.items():
        if target != usual:
            lines.append(
                f"Set apart: {', '.join(tasks)} → `{target[0]}` · `{target[1]}`"
            )
    off = [str(row["task"]) for row in rows if not row["enabled"]]
    if off:
        lines.append(
            f"Off: {'all of them' if len(off) == len(rows) else ', '.join(off)}"
        )
    return "\n".join(lines)[:1024]


def build_routing_embed(task_name: str | None = None) -> discord.Embed:
    """Per-task routing table. With ``task_name``, narrows to one row."""
    rows = ai_diagnostics_service.list_task_routing()
    if task_name:
        rows = [r for r in rows if r["task"] == task_name]
    embed = discord.Embed(
        title="AI Gateway — Routing",
        description=(
            "One model for each kind of request. This view does not invoke "
            "any provider."
        ),
        color=discord.Color.blurple(),
    )
    if not rows:
        embed.add_field(
            name="No matching task",
            value=f"Known tasks: {', '.join(t.value for t in AITask)}",
            inline=False,
        )
    elif task_name:
        row = rows[0]
        embed.add_field(
            name=str(row["task"]),
            value=(
                f"tier: `{row['tier']}`\n"
                f"provider: `{row['provider']}`\n"
                f"model: `{row['model']}`\n"
                f"timeout: `{row['timeout_seconds']}s`\n"
                f"enabled: `{row['enabled']}`"
            ),
        )
    else:
        for tier, label in _TIER_LABELS:
            embed.add_field(
                name=label,
                value=_tier_summary([r for r in rows if r["tier"] == tier]),
                inline=False,
            )
    embed.set_footer(
        text=(
            "Per-guild overrides from ai_guild_policy.default_provider / "
            "default_model take precedence at gateway time when set. "
            "Run !ai policy in a guild to see its typed overrides."
        ),
    )
    return embed
