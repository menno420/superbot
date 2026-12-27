"""Uwulock policy — the config read model for the uwulock subsystem.

Mirrors :mod:`services.karma_config`: canonical defaults (shared with the
:class:`SettingSpec` declarations in ``cogs/uwulock/schemas.py``), a frozen
read model, and :func:`load_policy`. Top-level imports are stdlib only; the
one cross-package import is function-local.
"""

from __future__ import annotations

from dataclasses import dataclass

SUBSYSTEM = "uwulock"

# Off until a server turns it on: rewriting members' messages is opt-in.
DEFAULT_ENABLED = False

# Lock length when `/speechlock add` (or the member menu) names no duration.
DEFAULT_MINUTES = 10
MIN_MINUTES = 1
MAX_MINUTES = 1440  # one day

# The speech style a lock uses when none is picked (the member menu, or
# `/speechlock add` without `style`). Keys come from utils/speech_styles.py.
DEFAULT_STYLE = "uwu"

# How far a style goes: light, standard or strong (utils/speech_engine.py).
DEFAULT_STRENGTH = "standard"

# How many members one server may have locked at once.
DEFAULT_MAX_LOCKED = 10
MIN_MAX_LOCKED = 1
MAX_MAX_LOCKED = 25


@dataclass(frozen=True)
class UwulockPolicy:
    """Resolved uwulock behaviour for one guild."""

    enabled: bool = DEFAULT_ENABLED
    default_minutes: int = DEFAULT_MINUTES
    max_locked: int = DEFAULT_MAX_LOCKED
    default_style: str = DEFAULT_STYLE


async def is_enabled(guild_id: int) -> bool:
    """Whether uwulock is on. The message stage asks before every rewrite."""
    from services.settings_resolution import resolve_value

    return bool(await resolve_value(guild_id, SUBSYSTEM, "enabled", DEFAULT_ENABLED))


async def load_strength(guild_id: int) -> str:
    """How far the styles go in this server."""
    from services.settings_resolution import resolve_value

    return str(await resolve_value(guild_id, SUBSYSTEM, "strength", DEFAULT_STRENGTH))


async def load_policy(guild_id: int) -> UwulockPolicy:
    """Load the effective :class:`UwulockPolicy` for ``guild_id``."""
    from services.settings_resolution import resolve_value

    enabled = await is_enabled(guild_id)
    default_minutes = await resolve_value(
        guild_id,
        SUBSYSTEM,
        "default_minutes",
        DEFAULT_MINUTES,
    )
    max_locked = await resolve_value(
        guild_id,
        SUBSYSTEM,
        "max_locked",
        DEFAULT_MAX_LOCKED,
    )
    default_style = await resolve_value(
        guild_id,
        SUBSYSTEM,
        "default_style",
        DEFAULT_STYLE,
    )
    return UwulockPolicy(
        enabled=enabled,
        default_minutes=default_minutes,
        max_locked=max_locked,
        default_style=str(default_style or DEFAULT_STYLE),
    )
