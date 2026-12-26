"""Only explicitly selected public names and registered setup slots may leave.

The preview belongs to one actor. Rebuild at approval and check again at the
gateway. Free text is deliberately discarded, never cleaned by guessing secrets.
"""

from __future__ import annotations

import re
import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from typing import Any

from services.guild_snapshot import ChannelMeta, GuildSnapshot

#: Three menus of 25.
MAX_NAMES = 75
_MAX_NAME = 40
_SAFE_NAME = re.compile(r"(?!.*\d{15})[\w-]{1,100}")
WELCOME_SLOT = ("welcome", "channel")


@dataclass(frozen=True)
class Preview:
    guild_id: int
    actor_id: int
    payload: dict[str, Any]
    named: tuple[ChannelMeta, ...]
    selected: frozenset[int]
    expires: float


@dataclass(frozen=True)
class Approved:
    """One-use permission. No callback or local state goes into the AIRequest."""

    preview: Preview
    snapshot: GuildSnapshot = field(repr=False)
    recheck: Callable[[], bool] = field(repr=False)
    used: bool = field(default=False, init=False)

    @property
    def actor_id(self) -> int:
        return self.preview.actor_id

    @property
    def guild_id(self) -> int:
        return self.preview.guild_id

    @property
    def payload(self) -> dict[str, Any]:
        return self.preview.payload

    @property
    def channels(self) -> dict[str, ChannelMeta]:
        return {f"c{i}": ch for i, ch in enumerate(self.preview.named, 1)}

    def valid(self) -> bool:
        return not self.used and _matches(self.preview, self.snapshot, self.actor_id)

    def consume(self) -> bool:
        if not self.valid():
            return False
        object.__setattr__(self, "used", True)
        return self.recheck()


def choices(snapshot: GuildSnapshot) -> tuple[ChannelMeta, ...]:
    """The channels a person may name to the AI."""
    public = [
        ch
        for ch in snapshot.channels
        if ch.public is True and ch.type == "text" and _SAFE_NAME.fullmatch(ch.name)
    ]
    return tuple(sorted(public, key=lambda ch: (ch.position, ch.id))[:MAX_NAMES])


def slots() -> dict[str, dict[str, Any]]:
    """What the AI may suggest a channel for: SuperBot's own list, no server data."""
    from core.runtime.subsystem_schema import get_schema
    from services.channel_slots import SLOTS
    from services.resource_health import is_staff_log

    found: dict[str, dict[str, Any]] = {}
    for feature, name in (WELCOME_SLOT, *SLOTS):
        schema = get_schema(feature)
        specs = (*schema.bindings, *schema.settings) if schema is not None else ()
        spec = next((s for s in specs if s.name == name), None)
        if spec is not None:
            found[f"{feature}.{name}"] = {
                "use": spec.hint,
                "staff_only": is_staff_log(feature, name),
            }
    return found


def build(
    snapshot: GuildSnapshot,
    selected: Iterable[int],
    *,
    actor_id: int,
    expires: float | None = None,
) -> Preview:
    """What would be sent for this selection."""
    picked = frozenset(selected)
    public = choices(snapshot)
    named = tuple(ch for ch in public if ch.id in picked)
    everything = sum(1 for ch in snapshot.channels if ch.public and ch.type == "text")
    return Preview(
        guild_id=snapshot.guild_id,
        payload={
            "channels": [
                {
                    "label": f"c{number}",
                    "name": ch.name[:_MAX_NAME],
                    "superbot_can_post": ch.bot_can_view
                    and ch.bot_can_send
                    and ch.bot_can_embed,
                }
                for number, ch in enumerate(named, 1)
            ],
            "other_public_channels": everything - len(named),
            "slots": slots(),
        },
        named=named,
        selected=picked,
        actor_id=actor_id,
        expires=time.monotonic() + 300 if expires is None else expires,
    )


def _matches(shown: Preview, now: GuildSnapshot, actor_id: int) -> bool:
    fresh = build(now, shown.selected, actor_id=actor_id)
    return (
        0 < actor_id == shown.actor_id
        and now.guild_id == shown.guild_id
        and time.monotonic() < shown.expires
        and bool(fresh.named)
        and shown.selected == {ch.id for ch in fresh.named}
        and fresh.named == shown.named
        and fresh.payload == shown.payload
    )


def approve(
    shown: Preview, now: GuildSnapshot, actor_id: int, *, recheck: Callable[[], bool]
) -> Approved | None:
    if not _matches(shown, now, actor_id):
        return None
    return Approved(
        build(now, shown.selected, actor_id=actor_id, expires=shown.expires),
        now,
        recheck,
    )
