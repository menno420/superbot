"""A member's own choice, shown on the shared scope panel.

Works for every declared choice preference: the feature declares a
:class:`~core.runtime.participation_schema.PreferenceSpec` and reads it with
:func:`utils.user_config_accessors.get_choice`; nothing here names a feature.
"""

from __future__ import annotations

import discord

from core.runtime.participation_schema import PreferenceSpec
from services.participation_mutation import (
    ParticipationMutationError,
    ParticipationMutationPipeline,
)
from utils.user_config_accessors import get_choice, get_preference, preference_key
from views.scope_panel import Choice, InEffect, ScopedSetting, ScopeError


class MyPreference(ScopedSetting):
    """One preference of the person pressing the buttons, in this server only."""

    follow_label = "Use the standard"
    audience = "Only for you, only in this server."

    def __init__(self, subsystem: str, spec: PreferenceSpec) -> None:
        self.subsystem = subsystem
        self.spec = spec
        self.title = f"👤 {spec.description}"
        labels = spec.value_labels or tuple(str(v) for v in spec.allowed_values)
        self.choices = tuple(
            Choice(str(value), label)
            for value, label in zip(spec.allowed_values, labels, strict=True)
        )
        self._labels = {choice.value: choice.label for choice in self.choices}

    async def read(self, interaction: discord.Interaction) -> InEffect:
        user_id, guild_id = interaction.user.id, interaction.guild_id or 0
        value = await get_choice(user_id, guild_id, self.subsystem, self.spec)
        saved = await get_preference(
            user_id,
            guild_id,
            preference_key(self.subsystem, self.spec.name),
        )
        # A stored value the feature no longer offers does not count.
        own = saved.value if saved.found and saved.value in self._labels else None
        standard = self._labels[str(self.spec.default)]
        return InEffect(
            value=self._labels[value],
            decided_by="you" if own is not None else "the standard",
            levels=(
                ("The standard", standard),
                ("You", self._labels[own] if own is not None else None),
            ),
            own=own,
            picked=own,
            without=standard,
        )

    async def write(self, interaction: discord.Interaction, own: object | None) -> None:
        user_id, pipeline = interaction.user.id, ParticipationMutationPipeline()
        where = {
            "user_id": user_id,
            "guild_id": interaction.guild_id or 0,
            "key": preference_key(self.subsystem, self.spec.name),
            "actor_id": user_id,
        }
        try:
            if own is None:
                await pipeline.clear_preference(**where)  # type: ignore[arg-type]
            else:
                await pipeline.set_preference(**where, value=own)  # type: ignore[arg-type]
        except ParticipationMutationError as exc:
            raise ScopeError("That could not be saved. Please try again.") from exc


__all__ = ["MyPreference"]
