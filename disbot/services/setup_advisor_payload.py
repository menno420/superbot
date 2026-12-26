"""What an outside AI gets to see of a server, and who said yes to it.

The one place that turns a server into text for the setup advisor. Three steps, and
no way around them:

1. :func:`build` keeps what may leave: names of channels that every member can see and
   that the person picked, how many other public channels there are, SuperBot's own
   list of slots, and the person's description with references to anything else
   taken out.
2. The person sees exactly that (``views.setup.ai_review.preview``).
3. :func:`approve` builds it again from the server as it is now. Only when nothing
   changed does it give an :class:`Approved`, the only thing
   :meth:`services.setup_ai_advisor.OpenAISetupAdvisor.ask` accepts.

Never sent: hidden channels and categories, topics, roles, members, messages, ids,
saved settings and the name of the server. A channel has a short label instead of its
id (``c1``), and only :class:`Approved` knows which channel that is.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Any

from services.guild_snapshot import ChannelMeta, GuildSnapshot

#: Three menus of 25.
MAX_NAMES = 75
_MAX_NAME = 40
MAX_DESCRIPTION = 600
REMOVED = "[removed]"

#: The welcome channel is a setting; the other slots are bindings.
WELCOME_SLOT = ("welcome", "channel")

_REFERENCE = re.compile(
    r"<[@#][!&]?\d+>|<a?:\w+:\d+>|https?://\S+|discord\.gg/\S+|\b\d{15,21}\b",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class Preview:
    """What would be sent. ``payload`` is the whole of it."""

    guild_id: int
    payload: dict[str, Any]
    named: tuple[ChannelMeta, ...]
    selected: frozenset[int]
    #: As typed; ``payload`` has the cleaned text.
    typed: str = field(repr=False)

    @property
    def description(self) -> str:
        return self.payload["description"]

    @property
    def shortened(self) -> bool:
        """Something was taken out of the description."""
        return REMOVED in self.description and REMOVED not in self.typed


@dataclass(frozen=True)
class Approved:
    """A payload a person has seen and sent. Only :func:`approve` makes one."""

    guild_id: int
    actor_id: int
    payload: dict[str, Any]
    #: label → channel
    channels: dict[str, ChannelMeta]
    snapshot: GuildSnapshot = field(repr=False)


def choices(snapshot: GuildSnapshot) -> tuple[ChannelMeta, ...]:
    """The channels a person may name to the AI."""
    public = [ch for ch in snapshot.channels if ch.public and ch.type == "text"]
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


def _clean(text: str, snapshot: GuildSnapshot) -> str:
    """The description without ids, links and names of hidden places.

    A hidden name that is an ordinary word ("staff") only counts with a ``#``:
    otherwise nobody could say that they have staff.
    """
    text = _REFERENCE.sub(REMOVED, " ".join(text.split()))
    public = {ch.name.lower() for ch in snapshot.channels if ch.public}
    public |= {cat.name.lower() for cat in snapshot.categories if cat.public}
    hidden = {ch.name for ch in snapshot.channels if not ch.public}
    hidden |= {cat.name for cat in snapshot.categories if not cat.public}
    for name in sorted(hidden, key=len, reverse=True):
        if not name.strip() or name.lower() in public:
            continue
        sign = "#?" if re.search(r"[\s_-]", name.strip()) else "#"
        text = re.sub(
            rf"(?<![\w-]){sign}{re.escape(name.strip())}(?![\w-])",
            REMOVED,
            text,
            flags=re.IGNORECASE,
        )
    return text[:MAX_DESCRIPTION]


def build(snapshot: GuildSnapshot, selected: Iterable[int], typed: str) -> Preview:
    """What would be sent for these channels and this description."""
    picked = frozenset(selected)
    public = choices(snapshot)
    named = tuple(ch for ch in public if ch.id in picked)
    everything = sum(1 for ch in snapshot.channels if ch.public and ch.type == "text")
    return Preview(
        guild_id=snapshot.guild_id,
        payload={
            "description": _clean(typed, snapshot),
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
        typed=typed,
    )


def approve(shown: Preview, now: GuildSnapshot, actor_id: int) -> Approved | None:
    """The preview, if the server still gives the same one. Otherwise ``None``.

    A channel that was hidden, renamed or removed since changes the payload.
    """
    fresh = build(now, shown.selected, shown.typed)
    if now.guild_id != shown.guild_id or fresh.payload != shown.payload:
        return None
    return Approved(
        guild_id=now.guild_id,
        actor_id=actor_id,
        payload=fresh.payload,
        channels={f"c{number}": ch for number, ch in enumerate(fresh.named, 1)},
        snapshot=now,
    )


__all__ = [
    "MAX_DESCRIPTION",
    "MAX_NAMES",
    "REMOVED",
    "WELCOME_SLOT",
    "Approved",
    "Preview",
    "approve",
    "build",
    "choices",
    "slots",
]
