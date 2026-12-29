"""Where the AI replies: one channel or one category, with the reason shown.

What applies is what :func:`services.ai_natural_language_policy.resolve` decides,
the same call every message goes through. Removing the exception is previewed by
asking that resolver about the same place without it, so the preview cannot drift
from what the bot does. Writes go through :mod:`services.ai_policy_mutation`.
"""

from __future__ import annotations

from typing import Any

import discord

from core.runtime.interaction_helpers import safe_defer, safe_edit, safe_followup
from services import ai_natural_language_policy as nlp
from utils.db import ai as ai_db
from views.base import interaction_is_admin
from views.scope_panel import Choice, InEffect, ScopedSetting, ScopeError, open_scope

_CHOICES = (
    Choice("always_reply", "Answers without being mentioned", "Joins in by itself"),
    Choice("mention_only", "Answers only when mentioned", "People type @ and its name"),
    Choice("disabled", "Stays quiet", "No AI replies here"),
)
_LABELS = {choice.value: choice.label for choice in _CHOICES}
_OFF = "AI is off for the whole server"

# Someone no level rule or role rule stops: this is about the place.
_ANY_LEVEL = 10**6


async def _decide(
    guild_id: int,
    category_id: int | None,
    channel_id: int,
) -> nlp.PolicyDecision:
    return await nlp.resolve(
        nlp.MessageContext(
            guild_id=guild_id,
            channel_id=channel_id,
            category_id=category_id,
            user_id=0,
            user_level=_ANY_LEVEL,
            user_role_ids=(),
            is_mention=True,
            is_fresh_user=False,
        ),
    )


async def server_decision(guild_id: int) -> nlp.PolicyDecision:
    """What the live resolver decides where no channel has its own rule."""
    return await _decide(guild_id, None, 0)


def _says(decision: nlp.PolicyDecision) -> str:
    return _LABELS.get(decision.effective_mode, _OFF)


def _row_mode(row: dict[str, Any] | None) -> str | None:
    mode = (row or {}).get("mode")
    return None if mode in (None, "inherit") else str(mode)


def _exception(row: dict[str, Any] | None) -> dict[str, Any] | None:
    """What this place sets itself, or ``None`` when it follows entirely."""
    if row is None:
        return None
    own = {
        "mode": row.get("mode") or "inherit",
        "min_level": row.get("min_level"),
        "cooldown_seconds": row.get("cooldown_seconds"),
    }
    follows = own["mode"] == "inherit" and own["min_level"] is None
    return None if follows and own["cooldown_seconds"] is None else own


class AIReplies(ScopedSetting):
    """AI replies in one channel, or in every channel of one category."""

    choices = _CHOICES

    def __init__(self, place: Any) -> None:
        # ``place`` may be Discord's light picker shell; id and name are enough.
        self.place = place
        self.is_category = place.type is discord.ChannelType.category
        self.follow_label = "Follow replies and limits above"
        name = place.name if self.is_category else f"#{place.name}"
        self.title = f"🤖 AI replies in {name}"[:256]
        self.here = "this category" if self.is_category else "this channel"

    def check(self, interaction: discord.Interaction) -> None:
        if not interaction_is_admin(interaction):
            raise ScopeError("Only server admins can change this.")
        guild = interaction.guild
        if guild is None or guild.get_channel(self.place.id) is None:
            raise ScopeError(f"I can't find {self.here} any more.")

    async def read(self, interaction: discord.Interaction) -> InEffect:
        guild: discord.Guild = interaction.guild  # type: ignore[assignment]
        place = guild.get_channel(self.place.id) or self.place
        server = await server_decision(guild.id)
        levels: list[tuple[str, str | None]] = [("The server", _says(server))]
        notes: list[str] = []
        above = None
        if self.is_category:
            row = await ai_db.get_category_policy(guild.id, place.id)
            now, without = await _decide(guild.id, place.id, 0), server
            channels = {c.id for c in getattr(place, "channels", ())}
            own_rule = {
                r["channel_id"]
                for r in await ai_db.list_channel_policies(guild.id)
                if _row_mode(r) and r["channel_id"] in channels
            }
            notes.append(
                f"Applies to {len(channels) - len(own_rule)} of its {len(channels)} "
                "channels; the others have their own choice.",
            )
        else:
            # Read live, so a channel moved to another category is right.
            category_id = getattr(place, "category_id", None)
            row = await ai_db.get_channel_policy(guild.id, place.id)
            now = await _decide(guild.id, category_id, place.id)
            without = await _decide(guild.id, category_id, 0)
            if category_id is not None:
                above = await ai_db.get_category_policy(guild.id, category_id)
                levels.append(("Its category", _LABELS.get(_row_mode(above) or "")))
        own, mode = _exception(row), _row_mode(row)
        levels.append((self.here.capitalize(), _LABELS.get(mode or "")))
        if server.effective_mode:
            notes.append(
                f"Members need level {now.effective_min_level} and wait "
                f"{now.effective_cooldown} seconds between answers. Admins need no level.",
            )
            wait_source = "the server"
            if (row or {}).get("cooldown_seconds") is not None:
                wait_source = self.here
            elif (above or {}).get("cooldown_seconds") is not None:
                wait_source = "its category"
            notes.append(
                f"Wait set by {wait_source}. Leave a limit empty to follow the level above. Zero removes the wait."
            )
        decided_by = {
            "channel": "this channel",
            "category": self.here if self.is_category else "its category",
        }.get(now.effective_source, "the server")
        return InEffect(
            value=_says(now),
            decided_by=decided_by,
            levels=tuple(levels),
            own=own,
            picked=mode,
            without=_says(without),
            notes=tuple(notes),
        )

    def exception_for(self, value: str, own: object | None) -> object:
        kept: dict[str, Any] = own if isinstance(own, dict) else {}
        return {"min_level": None, "cooldown_seconds": None, **kept, "mode": value}

    async def write(self, interaction: discord.Interaction, own: object | None) -> None:
        from services import ai_policy_mutation as mutation

        values: dict[str, Any] = (
            own  # type: ignore[assignment]
            if own is not None
            else {"mode": "inherit", "min_level": None, "cooldown_seconds": None}
        )
        save = (
            mutation.set_category_policy
            if self.is_category
            else mutation.set_channel_policy
        )
        try:
            # The answer style belongs to the Behavior panel; leave it alone.
            await save(
                interaction.guild_id,  # type: ignore[arg-type]
                self.place.id,
                **values,
                actor=interaction.user,
            )
        except mutation.UnauthorizedAIPolicyMutationError as exc:
            raise ScopeError("Only server admins can change this.") from exc
        except mutation.AIPolicyMutationError as exc:
            raise ScopeError("That could not be saved. Please try again.") from exc

    def extras(self) -> list[discord.ui.Item]:
        from views.ai.policy.server import OpenButton

        return [_LimitsButton(), OpenButton("Whole server", "🌐", "hub:ai_server")]


class _LimitsButton(discord.ui.Button):  # type: ignore[type-arg]
    def __init__(self) -> None:
        super().__init__(label="Level and waiting time", emoji="⏱️", row=2)

    async def callback(self, interaction: discord.Interaction) -> None:
        await interaction.response.send_modal(LimitsModal(self.view))


class LimitsModal(discord.ui.Modal, title="Level and waiting time"):  # type: ignore[call-arg]
    """Two numbers for this place; empty follows the default."""

    min_level: discord.ui.TextInput = discord.ui.TextInput(
        label="Lowest level that gets answers",
        placeholder="Empty uses the level above",
        required=False,
        max_length=4,
    )
    cooldown: discord.ui.TextInput = discord.ui.TextInput(
        label="Seconds between answers for one person",
        placeholder="Empty uses the level above",
        required=False,
        max_length=6,
    )

    def __init__(self, panel: Any) -> None:
        super().__init__()
        self.panel = panel
        own = panel.state.own or {}
        # An empty field clears, so the form opens on what is set.
        level, wait = own.get("min_level"), own.get("cooldown_seconds")
        self.min_level.default = None if level is None else str(level)
        self.cooldown.default = None if wait is None else str(wait)

    async def on_submit(self, interaction: discord.Interaction) -> None:
        typed = [self.min_level.value.strip(), self.cooldown.value.strip()]
        if any(t and not (t.isascii() and t.isdecimal()) for t in typed):
            await interaction.response.send_message(
                "❌ Use whole numbers, or leave a field empty.",
                ephemeral=True,
            )
            return
        level, wait = (int(t) if t else None for t in typed)
        mode = (self.panel.state.own or {}).get("mode", "inherit")
        own = {"mode": mode, "min_level": level, "cooldown_seconds": wait}
        await self.panel.save(interaction, _exception(own))


class _PlacePick(discord.ui.ChannelSelect):  # type: ignore[type-arg]
    def __init__(self, kind: discord.ChannelType) -> None:
        name = "category" if kind is discord.ChannelType.category else "channel"
        super().__init__(placeholder=f"Pick a {name}…", channel_types=[kind], row=0)

    async def callback(self, interaction: discord.Interaction) -> None:
        if not await safe_defer(interaction):
            return
        try:
            embed, panel = await open_scope(interaction, AIReplies(self.values[0]))
        except ScopeError as exc:
            await safe_followup(interaction, f"❌ {exc}", ephemeral=True)
            return
        from views.ai.policy.chooser import add_back_to_policy

        add_back_to_policy(panel)
        await safe_edit(interaction, embed=embed, view=panel)


class PlaceSelectView(discord.ui.View):
    """Pick the channel or the category to look at."""

    def __init__(self, kind: discord.ChannelType) -> None:
        super().__init__(timeout=180)
        self.add_item(_PlacePick(kind))

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction_is_admin(interaction):
            return True
        await interaction.response.send_message(
            "❌ Administrator permission required.",
            ephemeral=True,
        )
        return False


__all__ = ["AIReplies", "LimitsModal", "PlaceSelectView"]
