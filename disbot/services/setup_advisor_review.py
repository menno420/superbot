"""Check the prepared setup changes: can each one do its job in this server?

The **Check these changes** button of Final Review. It looks at the changes that are
really prepared, one by one, with the bot's own checks. No AI is asked and nothing
leaves the bot.

Three answers per change, never a fourth: it can work, it will not work (with why), or
it could not be checked. "Everything can work" is only said when every change was
checked, and an empty draft says that there was nothing to check.

Hard contract (enforced by ``tests/unit/invariants/test_setup_advisor_readonly.py``):

* **No mutation.** It reads the cache of the server and the settings, and returns text.
* **Never on the critical path.** A failure becomes "could not be checked"; it never
  raises into the caller and never blocks applying.
"""

from __future__ import annotations

import logging
from collections.abc import Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Literal

if TYPE_CHECKING:
    from services.setup_change_text import ChangeText
    from services.setup_operations import SetupOperation

logger = logging.getLogger("bot.services.setup_advisor_review")

Verdict = Literal["works", "fails", "unknown"]

NOTHING_PREPARED = "There are no prepared changes, so there was nothing to check."


@dataclass(frozen=True)
class CheckedChange:
    title: str
    verdict: Verdict
    why: str = ""


@dataclass(frozen=True)
class DraftReview:
    """What was found, in the words of the screen."""

    checks: tuple[CheckedChange, ...] = ()

    def having(self, verdict: Verdict) -> tuple[CheckedChange, ...]:
        return tuple(check for check in self.checks if check.verdict == verdict)

    @property
    def all_work(self) -> bool:
        return bool(self.checks) and len(self.having("works")) == len(self.checks)

    @property
    def summary(self) -> str:
        total = len(self.checks)
        if not total:
            return NOTHING_PREPARED
        if self.all_work:
            some = "The prepared change" if total == 1 else f"All {total} changes"
            return (
                f"{some} can work: what they need is there and I may do it. "
                "Whether they suit your server is up to you."
            )
        parts = []
        if fails := len(self.having("fails")):
            parts = [f"**{fails} of {total}** will not work like this."]
        if unknown := len(self.having("unknown")):
            parts = [*parts, f"I could not check **{unknown} of {total}**."]
        if works := len(self.having("works")):
            parts = [*parts, f"{works} can work."]
        return " ".join(parts)


async def review_draft(guild: Any, ops: Sequence[SetupOperation]) -> DraftReview:
    """Check these prepared changes against the server as it is now."""
    from services.setup_change_text import describe_all

    ops = list(ops)
    if not ops:
        return DraftReview()
    try:
        texts: list[ChangeText | None] = [*await describe_all(ops, guild)]
    except Exception:  # noqa: BLE001 — advisory only; never raise
        logger.warning("setup review: changes not described", exc_info=True)
        texts = [None] * len(ops)
    staff_roles = await _staff_roles(guild)
    return DraftReview(
        tuple(
            [
                _checked(guild, op, text, staff_roles)
                for op, text in zip(ops, texts, strict=True)
                if text is None or text.changes
            ]
        )
    )


async def _staff_roles(guild: Any) -> list[Any]:
    try:
        from services.server_logging import log_staff_roles

        return await log_staff_roles(guild)
    except Exception:  # noqa: BLE001 — without them a staff log counts as not private
        logger.warning("setup review: staff roles unavailable", exc_info=True)
        return []


def _checked(
    guild: Any, op: SetupOperation, text: ChangeText | None, staff_roles: list[Any]
) -> CheckedChange:
    title = text.title if text is not None else op.kind.replace("_", " ")
    if text is not None and text.blocked:
        return CheckedChange(title, "fails", text.blocked)
    from services import setup_choices

    if setup_choices.handles(op):
        if text is None or text.read_failed:
            return CheckedChange(title, "unknown", "I could not check this choice.")
        return CheckedChange(title, "works", "")
    try:
        verdict, why = _verdict(guild, op, staff_roles)
    except Exception:  # noqa: BLE001 — advisory only; never raise
        logger.warning("setup review: %s not checked", op.kind, exc_info=True)
        verdict, why = "unknown", "Something went wrong while checking."
    return CheckedChange(title, verdict, why)


def _verdict(
    guild: Any, op: SetupOperation, staff_roles: list[Any]
) -> tuple[Verdict, str]:
    from core.runtime import guild_resources
    from services import resource_health
    from services.setup_capabilities import Action, assess

    if op.kind.startswith("bind_"):
        spec = _spec(op.subsystem, op.binding_name, "bindings")
        if spec is None:
            return "fails", "SuperBot has nothing to connect this to."
        if op.target_id is None:
            return "fails", "No channel or role was chosen."
        found = resource_health.inspect_choice(
            guild, op.subsystem, spec, int(op.target_id), staff_roles
        )
        if found.status == resource_health.OK:
            return "works", ""
        if found.status == resource_health.UNKNOWN:
            return "unknown", found.message
        if found.status == resource_health.STALE_BINDING:
            return "fails", f"I can't find that {spec.kind.value} any more."
        return "fails", found.message
    if op.kind in ("create_channel", "create_category"):
        return _from_check(assess(Action.CREATE_CHANNEL, guild))
    if op.kind in ("create_role", "create_managed_role"):
        return _from_check(assess(Action.CREATE_ROLE, guild))
    if op.kind == "set_role_threshold":
        role = guild_resources.resolve_role(guild, role_id=int(op.target_id or 0))
        if role is None:
            return "fails", "I can't find that role any more."
        return _from_check(assess(Action.MANAGE_ROLE, guild, role=role))
    if op.kind in ("set_cog_routing", "set_cleanup_policy"):
        return _place(guild, op)
    if op.kind == "set_setting":
        return _setting(guild, op)
    if op.kind == "clear_binding":
        return "works", ""
    return "unknown", "I have no check for this kind of change."


def _setting(guild: Any, op: SetupOperation) -> tuple[Verdict, str]:
    from core.runtime import guild_resources
    from services.settings_resolution import value_problem
    from services.setup_capabilities import Action, assess

    spec = _spec(op.subsystem, op.setting_name, "settings")
    if spec is None:
        return "fails", "SuperBot does not have this setting."
    value = str(op.value if op.value is not None else "").strip()
    if spec.input_hint not in ("channel", "role"):
        problem = None if op.value is None else value_problem(spec, op.value)
        return ("fails", problem) if problem else ("works", "")
    if not value or value == "0":
        return "works", ""  # emptied on purpose
    if not value.isdigit():
        return "fails", f"That is not a {spec.input_hint}."
    if spec.input_hint == "role":
        role = guild_resources.resolve_role(guild, role_id=int(value))
        if role is None:
            return "fails", "I can't find that role any more."
        # Some role settings hand the role out, others only recognise it.
        return "unknown", "The role exists. I did not check whether I may give it."
    channel = guild_resources.resolve_channel(guild, channel_id=int(value))
    if channel is None:
        return "fails", "I can't find that channel any more."
    return _from_check(assess(Action.EMBED, guild, channel=channel))


def _place(guild: Any, op: SetupOperation) -> tuple[Verdict, str]:
    """A choice for the server, a category or a channel."""
    from core.runtime import guild_resources
    from services.setup_capabilities import Action, assess

    channel = None
    if op.target_kind in ("channel", "category"):
        channel = guild_resources.resolve_channel(
            guild, channel_id=int(op.target_id or 0)
        )
        if channel is None:
            return "fails", f"I can't find that {op.target_kind} any more."
    if op.kind == "set_cog_routing":
        return "works", ""
    if not (isinstance(op.value, dict) and op.value.get("delete_invalid_commands")):
        return "works", ""
    if channel is not None and op.target_kind == "channel":
        return _from_check(assess(Action.CLEANUP, guild, channel=channel))
    rooms = guild.text_channels if channel is None else channel.text_channels
    closed = [
        room
        for room in rooms
        if not assess(Action.CLEANUP, guild, channel=room).available
    ]
    if closed:
        return "unknown", f"I may not remove messages in {len(closed)} channels there."
    return "works", ""


def _from_check(check: Any) -> tuple[Verdict, str]:
    from services.setup_capabilities import Status

    if check.available:
        return "works", ""
    missing = ", ".join(p.replace("_", " ").title() for p in check.missing)
    why = f"I miss {missing}. {check.reason}" if missing else check.reason
    return ("unknown" if check.status is Status.UNKNOWN else "fails"), why


def _spec(subsystem: str, name: str | None, kind: str) -> Any:
    from core.runtime.subsystem_schema import get_schema

    schema = get_schema(subsystem)
    specs = getattr(schema, kind) if schema is not None else ()
    return next((spec for spec in specs if spec.name == name), None)


__all__ = ["NOTHING_PREPARED", "CheckedChange", "DraftReview", "review_draft"]
