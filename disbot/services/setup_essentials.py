"""The one "how set up is this server?" checklist — six plain-language essentials.

The 2026-12-20 fresh-server test found three setup screens disagreeing right
after a finished setup: the wizard said "Help desk on", **Check my setup** said
"5 of 6 essentials" with the help desk missing, and **Server Management** said
"15% configured — more to do" next to "No configuration issues need attention".
They measured different things and never said so:

* Check my setup asked :mod:`services.setup_readiness` whether each essential's
  *declared schema* had a bound binding or a non-default setting — but the help
  desk keeps its configuration in its own ticket table and declares no schema,
  so it could never read as done;
* Server Management showed the readiness *aggregate* — the share of every
  optional setting across ~40 subsystems that differs from its default — which
  is not a completeness score for setup at all.

This module is now the single answer all of them render: the same six
essentials, each probed where its configuration actually lives. Read-only and
fail-safe (a probe that errors reads as "not set up", never raises).
"""

from __future__ import annotations

import logging
from dataclasses import dataclass

logger = logging.getLogger("bot.services.setup_essentials")

#: The essentials, in display order: ``(subsystem key, plain label)``.
ESSENTIALS: tuple[tuple[str, str], ...] = (
    ("welcome", "Greeting new members"),
    ("moderation", "Moderator tools"),
    ("automod", "Spam & bad-link protection"),
    ("logging", "Activity logging"),
    ("xp", "Member rewards"),
    ("ticket", "Help desk"),
)


@dataclass(frozen=True)
class Essential:
    key: str
    label: str
    done: bool


@dataclass(frozen=True)
class EssentialsStatus:
    """The checklist plus its count — the one number every setup screen shows."""

    items: tuple[Essential, ...]

    @property
    def done(self) -> int:
        return sum(1 for item in self.items if item.done)

    @property
    def total(self) -> int:
        return len(self.items)

    @property
    def complete(self) -> bool:
        return self.done == self.total

    def headline(self) -> str:
        """``"5 of 6 essentials set up"`` — the shared phrasing."""
        return f"{self.done} of {self.total} essentials set up"


async def _help_desk_on(guild_id: int) -> bool | None:
    """True when tickets are enabled with a staff role (``None`` = unknown)."""
    try:
        from services import ticket_service

        cfg = await ticket_service.get_config(guild_id)
    except Exception:  # noqa: BLE001 — a probe must never break a status screen
        logger.debug("setup_essentials: ticket config read failed", exc_info=True)
        return None
    return bool(cfg is not None and cfg.is_set_up)


async def _has_channel(key: str, guild_id: int) -> bool | None:
    """True when the feature knows where to post (``None`` = unknown).

    Greeting and logging are switched on by default in places, and without a
    channel they do nothing at all.
    """
    try:
        if key == "welcome":
            from services.welcome_config import load_policy

            return (await load_policy(guild_id)).channel_id is not None
        from utils.guild_config_accessors import get_setting_value
        from utils.settings_keys import LOGGING_MOD_CHANNEL

        return bool(await get_setting_value(guild_id, LOGGING_MOD_CHANNEL))
    except Exception:  # noqa: BLE001 — a probe must never break a status screen
        logger.debug("setup_essentials: %s channel read failed", key, exc_info=True)
        return None


async def collect(guild_id: int, *, guild=None) -> EssentialsStatus:  # noqa: ANN001
    """Probe every essential for *guild_id* and return the checklist.

    *guild* is passed through to :func:`services.setup_readiness.collect` when
    given; callers that already own a health pass should omit it.
    """
    by_name: dict = {}
    try:
        from services import setup_readiness

        if guild is not None:
            report = await setup_readiness.collect(guild_id, guild=guild)
        else:
            report = await setup_readiness.collect(guild_id)
        by_name = {sr.subsystem: sr for sr in report.per_subsystem}
    except Exception:  # noqa: BLE001
        logger.warning("setup_essentials: readiness read failed", exc_info=True)

    def _from_readiness(key: str) -> bool:
        sr = by_name.get(key)
        return sr is not None and (sr.bindings_bound + sr.settings_configured) > 0

    items: list[Essential] = []
    for key, label in ESSENTIALS:
        done = _from_readiness(key)
        if done and key in ("welcome", "logging") and not by_name[key].bindings_bound:
            # A switch that is on without its channel is not set up.
            done = await _has_channel(key, guild_id) is not False
        if key == "ticket":
            # The help desk's real state lives in its own config row.
            live = await _help_desk_on(guild_id)
            if live is not None:
                done = live
        items.append(Essential(key, label, done))
    return EssentialsStatus(tuple(items))
