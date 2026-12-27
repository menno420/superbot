"""Strategy memory browse / mine / audit embeds (PR-F).

Read-only renderers. All writes still flow through
:mod:`services.btd6_strategy_mutation`; this module never touches
``utils.db.btd6_strategies`` directly.

Renderers:

* :func:`build_browse_embed` — published strategies catalog.
* :func:`open_browser` — the same catalog with a menu to open one.
* :func:`build_mine_embed` — caller's own submissions for the guild.
* :func:`build_detail_embed` — single-strategy drill-down with
  provenance labels.
* :func:`build_audit_embed` — per-strategy audit log.
"""

from __future__ import annotations

from typing import Any

import discord

from core.runtime.interaction_helpers import safe_defer, safe_followup
from views.base import BaseView

_DEFAULT_PAGE_SIZE = 10
_MAX_PAGE_SIZE = 25


def _clamp(limit: int) -> int:
    return max(1, min(int(limit), _MAX_PAGE_SIZE))


def _visibility_badge(row: dict[str, Any]) -> str:
    return "📦 published" if row.get("visibility") == "published" else "🛡️ this server"


_STATUS_LABELS = {
    "draft": "waiting for staff",
    "pending": "waiting for staff",
    "rejected": "rejected",
    "unpublished": "no longer published",
}


def _approval_label(row: dict[str, Any]) -> str:
    status = row.get("approval_status", "draft")
    if status == "approved":
        by = {"ai": " by AI", "staff": " by staff"}.get(row.get("approved_by") or "")
        return f"approved{by or ''}"
    return _STATUS_LABELS.get(status, status)


def _cut(text: str, limit: int) -> str:
    text = " ".join(text.split())
    return text if len(text) <= limit else text[: limit - 1] + "…"


def summarize_row(row: dict[str, Any]) -> str:
    """One strategy on one line, short enough for ten in a message, 25 in an embed."""
    title = _cut(row.get("title") or "(untitled)", 60)
    summary = _cut(row.get("summary") or "", 70)
    return (
        f"{_visibility_badge(row)} · {_approval_label(row)} · **{title}** — {summary}"
    )


# ---------------------------------------------------------------------------
# Browse (published catalog)
# ---------------------------------------------------------------------------


async def build_browse_embed(*, limit: int = _DEFAULT_PAGE_SIZE) -> discord.Embed:
    from services import btd6_strategy_service

    return _browse_embed(
        await btd6_strategy_service.list_published(limit=_clamp(limit)),
    )


def _browse_embed(rows: list[dict[str, Any]]) -> discord.Embed:
    embed = discord.Embed(
        title="🐵 BTD6 — Published strategies",
        description="Newest first.",
        color=discord.Color.green(),
    )
    if not rows:
        embed.description = "No published strategies yet."
        return embed
    for row in rows:
        embed.add_field(
            name=f"#{row['id']}",
            value=summarize_row(row),
            inline=False,
        )
    embed.set_footer(text="Read one with !btd6 strat strategy <number>")
    return embed


class _StrategySelect(discord.ui.Select):
    """Open one strategy from the list above it."""

    def __init__(self, rows: list[dict[str, Any]]) -> None:
        super().__init__(
            placeholder="Read a strategy…",
            options=[
                discord.SelectOption(
                    label=_cut(f"#{row['id']} {row.get('title') or '(untitled)'}", 100),
                    value=str(row["id"]),
                )
                for row in rows[:_MAX_PAGE_SIZE]
            ],
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        if not await safe_defer(interaction, ephemeral=True):
            return
        payload = await build_detail_embed(
            int(self.values[0]),
            viewer_guild_id=interaction.guild_id,
            viewer=interaction.user,
        )
        if isinstance(payload, str):
            await safe_followup(interaction, payload, ephemeral=True)
        else:
            await safe_followup(interaction, embed=payload, ephemeral=True)


async def open_browser(interaction: discord.Interaction) -> None:
    """The published strategies, privately, with a menu to read one."""
    from services import btd6_strategy_service

    if not await safe_defer(interaction, ephemeral=True):
        return
    rows = await btd6_strategy_service.list_published(limit=_DEFAULT_PAGE_SIZE)
    view = None
    if rows:
        view = BaseView(interaction.user, timeout=300)
        view.add_item(_StrategySelect(rows))
    await safe_followup(
        interaction,
        embed=_browse_embed(rows),
        view=view,
        ephemeral=True,
    )


# ---------------------------------------------------------------------------
# Mine (caller's own submissions)
# ---------------------------------------------------------------------------


async def build_mine_embed(
    guild_id: int,
    submitter_id: int,
    *,
    limit: int = _DEFAULT_PAGE_SIZE,
) -> discord.Embed:
    from services import btd6_strategy_service

    rows = await btd6_strategy_service.list_mine(
        guild_id,
        submitter_id,
        limit=_clamp(limit),
    )
    embed = discord.Embed(
        title="🐵 BTD6 — My strategy submissions",
        description="What you sent in on this server, newest first.",
        color=discord.Color.green(),
    )
    if not rows:
        embed.description = "You have not sent in any strategies on this server."
        return embed
    for row in rows:
        embed.add_field(
            name=f"#{row['id']}",
            value=summarize_row(row),
            inline=False,
        )
    return embed


# ---------------------------------------------------------------------------
# Detail (single drill-down)
# ---------------------------------------------------------------------------


async def build_detail_embed(
    strategy_id: int,
    *,
    viewer_guild_id: int | None = None,
    viewer: Any = None,
) -> discord.Embed | str:
    """Render the detail for one strategy.

    Returns ``str`` when:

    * The strategy does not exist.
    * ``viewer`` may not see it: it belongs to another server, or it was
      rejected or still waits for staff (``btd6_strategy_service.may_view``).
    """
    from services import btd6_strategy_service

    row = await btd6_strategy_service.get(strategy_id)
    if row is None:
        return f"Strategy #{strategy_id} not found."

    if not btd6_strategy_service.may_view(row, guild_id=viewer_guild_id, viewer=viewer):
        return f"Strategy #{strategy_id} is not visible here."

    embed = discord.Embed(
        title=f"🐵 BTD6 — Strategy #{row['id']}: {row.get('title') or '(untitled)'}",
        description=row.get("summary") or "(no summary)",
        color=discord.Color.green(),
    )
    embed.add_field(name="Visibility", value=_visibility_badge(row), inline=True)
    embed.add_field(name="Approval", value=_approval_label(row), inline=True)
    embed.add_field(
        name="Version",
        value=str(row.get("version") or 1),
        inline=True,
    )
    if row.get("map"):
        embed.add_field(name="Map", value=row["map"], inline=True)
    if row.get("mode"):
        embed.add_field(name="Mode", value=row["mode"], inline=True)
    if row.get("difficulty"):
        embed.add_field(name="Difficulty", value=row["difficulty"], inline=True)
    if row.get("hero"):
        embed.add_field(name="Hero", value=row["hero"], inline=True)
    if row.get("towers"):
        towers_str = ", ".join(str(t) for t in row["towers"][:10])
        embed.add_field(name="Towers", value=towers_str, inline=False)
    if row.get("steps"):
        steps_str = "\n".join(f"• {s}" for s in row["steps"][:6])
        embed.add_field(name="Steps", value=steps_str or "—", inline=False)
    here = viewer_guild_id in {row.get("origin_guild_id"), row.get("current_guild_id")}
    embed.set_footer(text="From this server" if here else "From another server")
    return embed


# ---------------------------------------------------------------------------
# Audit log (per-strategy)
# ---------------------------------------------------------------------------


async def build_audit_embed(
    strategy_id: int,
    *,
    viewer_guild_id: int | None,
) -> discord.Embed:
    """The log of one strategy, only for a server the strategy belongs to.

    A strategy of another server looks the same as one that does not exist.
    """
    from services import btd6_strategy_service

    strategy = await btd6_strategy_service.get(strategy_id) or {}
    homes = {strategy.get("origin_guild_id"), strategy.get("current_guild_id")}
    rows = []
    if viewer_guild_id is not None and viewer_guild_id in homes:
        rows = await btd6_strategy_service.audit_for(strategy_id)
    embed = discord.Embed(
        title=f"🐵 BTD6 — Strategy #{strategy_id} audit",
        description=f"Showing {len(rows)} audit row(s).",
        color=discord.Color.green(),
    )
    if not rows:
        embed.description = f"No audit rows for strategy #{strategy_id}."
        return embed
    for r in rows[:_MAX_PAGE_SIZE]:
        when = r.get("created_at")
        when_str = when.isoformat(timespec="minutes") if when else "—"
        embed.add_field(
            name=f"`{r.get('action')}` · {r.get('actor_kind')}",
            value=(f"actor_id=`{r.get('actor_id') or '—'}` · at=`{when_str}`"),
            inline=False,
        )
    return embed


__all__ = [
    "build_audit_embed",
    "build_browse_embed",
    "build_detail_embed",
    "build_mine_embed",
    "open_browser",
    "summarize_row",
]
