"""A prepared setup change in the words of a server owner.

The text comes from the change that will run and from what the setting is called
in its own feature (``label`` on the specs). Nothing is made up here: without a
reason there is no reason, and a value that could not be read says so.
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from core.runtime import guild_resources
from services.change_words import NAMES_FILE
from services.setup_change_plan import ChangePlanEntry, ChangeValue
from services.setup_progress import RECOMMENDED

if TYPE_CHECKING:
    from services.setup_operations import SetupOperation

logger = logging.getLogger("bot.services.setup_change_text")

NOT_SET = "not set"
CANT_TELL = "can't tell"
_DISABLED = "comparison is switched off"


@dataclass(frozen=True)
class ChangeText:
    group: str
    title: str
    now: str
    after: str
    #: Only for SuperBot's own suggestions.
    why: str = ""
    #: What the setting does, from its feature.
    detail: str = ""
    changes: bool = True
    creates: bool = False
    blocked: str = ""
    read_failed: bool = False
    # Labels can coincide for distinct deleted targets. Keep the comparison
    # in memory only, out of user-facing copy and diagnostic reprs.
    comparison: tuple[ChangeValue, ChangeValue] | None = field(default=None, repr=False)

    def line(self) -> str:
        """The result alone: ``Moderation log → #mod-logs``."""
        return self.title if self.after == "on" else f"{self.title} → {self.after}"

    def compare(self) -> str:
        return f"{self.title}: {self.now} → {self.after}"


def _named(name: str | None) -> str:
    return (name or "").replace("_", " ").strip().capitalize() or "Setting"


def _setting_name(subsystem: str, name: str | None) -> str:
    """The control panel's words for a setting, so nobody reads ``Xp cooldown``."""
    try:
        words = json.loads(NAMES_FILE.read_text(encoding="utf-8"))["settings"]
        return words[subsystem][name]["label"]
    except (OSError, KeyError, ValueError, TypeError):
        return ""


def _feature(subsystem: str) -> str:
    from utils.feature_cards import feature_name

    return feature_name(subsystem)


def _spec(op: SetupOperation) -> Any:
    from core.runtime.subsystem_schema import get_schema

    schema = get_schema(op.subsystem)
    if schema is None:
        return None
    specs, name = (
        (schema.settings, op.setting_name)
        if op.setting_name
        else (schema.bindings, op.binding_name)
    )
    return next((spec for spec in specs if spec.name == name), None)


def slot_words(rec: Any) -> tuple[str, str]:
    """``("Logs", "Moderation log")`` for a suggestion, as the check screen says it."""
    from services.resource_health import is_staff_log
    from services.setup_operations import operations_from_recommendations

    spec = _spec(operations_from_recommendations([rec])[0])
    staff = is_staff_log(rec.subsystem, rec.binding_name)
    return (
        "Logs" if staff else _feature(rec.subsystem),
        getattr(spec, "label", "") or _named(rec.binding_name),
    )


def _place(guild: Any, target: Any, kind: str) -> str:
    """A channel, category or role the reader can recognise."""
    if target in (None, "", 0, "0"):
        return NOT_SET
    try:
        number = int(target)
    except (TypeError, ValueError):
        return f"**{target}**"
    if kind == "role":
        found = guild_resources.resolve_role(guild, role_id=number)
    else:
        found = guild_resources.resolve_channel(guild, channel_id=number)
    if found is None:
        return f"a {kind} that is gone"
    return f"**{found.name}**" if kind == "category" else found.mention


def _setting_value(value: Any, spec: Any, guild: Any) -> str:
    hint = getattr(spec, "input_hint", "")
    if hint in ("channel", "role"):
        return _place(guild, value, hint)
    if getattr(spec, "value_type", None) is bool or isinstance(value, bool):
        return "on" if str(value).lower() in ("true", "yes", "on", "1") else "off"
    if value is None or value == "":
        return NOT_SET
    return str(value).replace("_", " ")


def _tidy(value: Any) -> str:
    """What happens to commands somebody mistyped."""
    if not value.get("delete_invalid_commands"):
        return "stay"
    seconds = int(value.get("delete_after_seconds") or 0)
    when = f"after {seconds} seconds" if seconds else "right away"
    also = ", failed ones too" if value.get("delete_failed_commands") else ""
    return f"removed {when}{also}"


def _where(op: SetupOperation, guild: Any) -> str:
    if op.target_kind in ("channel", "category"):
        return f"in {_place(guild, op.target_id, op.target_kind)}"
    return "in the whole server"


def _value(value: ChangeValue, show: Any) -> str:
    if value.kind == "unknown":
        return CANT_TELL
    return NOT_SET if value.kind == "absent" else show(value.value)


def _words(entry: ChangePlanEntry, guild: Any) -> tuple[str, str, str, str]:
    """``(group, title, now, after)`` for one kind of change."""
    from services.resource_health import is_staff_log

    op, kind = entry.op, entry.op.kind
    from services import setup_choices

    if setup_choices.handles(op):
        title = {
            "ticket": "Support tickets",
            "moderation": "Staff role",
            "command_access": "Command channels",
        }[op.subsystem]
        return (
            "Server",
            title,
            _value(entry.current, lambda v: setup_choices.words(op, v)),
            _value(entry.proposed, lambda v: setup_choices.words(op, v)),
        )
    spec = _spec(op)
    label = (
        _setting_name(op.subsystem, op.setting_name)
        or getattr(spec, "label", "")
        or _named(op.setting_name or op.binding_name)
    )
    if kind.startswith("bind_") or kind in (
        "clear_binding",
        "create_channel",
        "create_role",
        "create_category",
    ):
        staff = is_staff_log(op.subsystem, op.binding_name or "")
        what = str(getattr(getattr(spec, "kind", None), "value", "") or "channel")
        target = kind.partition("_")[2]
        what = target if target in ("channel", "role", "category") else what
        now = _value(entry.current, lambda v: _place(guild, v, what))
        if entry.creates:
            sign = {"channel": "#", "role": "@"}.get(what, "")
            after = f"new **{sign}{entry.proposed.value}**"
            after += " (staff only)" if staff and what == "channel" else ""
        elif isinstance(entry.proposed.value, str):
            after = f"**{entry.proposed.value}**"  # by name: nothing to point at yet
        else:
            after = _value(entry.proposed, lambda v: _place(guild, v, what))
        return ("Logs" if staff else _feature(op.subsystem)), label, now, after
    if kind == "set_setting":
        now = _value(entry.current, lambda v: _setting_value(v, spec, guild))
        after = _value(entry.proposed, lambda v: _setting_value(v, spec, guild))
        return _feature(op.subsystem), label, now, after
    if kind == "set_cleanup_policy":
        now = _value(entry.current, _tidy)
        after = _value(entry.proposed, _tidy)
        return "Mistyped commands", _where(op, guild).capitalize(), now, after
    if kind == "set_cog_routing":
        title = f"{_feature(str(op.value))} {_where(op, guild)}"
        now = _value(entry.current, lambda v: "on" if v else "off")
        after = "on" if entry.proposed.value is True else "off"
        return "Features per channel", title, now, after
    if kind == "set_role_threshold":
        unit = "days in the server" if op.setting_name == "time" else "level"
        after = f"{op.value} {unit}" if unit != "level" else f"level {op.value}"
        title = f"{_place(guild, op.target_id, 'role')} is given automatically"
        now = _value(entry.current, lambda v: str(v) if v else NOT_SET)
        return "Roles by time and level", title, now, after
    if kind == "create_managed_role":
        return "Roles", f"**@{op.resource_name}**", "does not exist", "new role"
    if kind.endswith("_automation_rule"):
        after = {
            "add_automation_rule": "added, switched off",
            "enable_automation_rule": "on",
        }.get(kind, "off")
        title = f"**{op.automation_rule_name or 'A post'}**"
        return "Automatic posts", title, CANT_TELL, after
    return "Other", _named(kind), CANT_TELL, CANT_TELL


def describe(entry: ChangePlanEntry, guild: Any) -> ChangeText:
    op = entry.op
    metadata = op.metadata or {}
    group, title, now, after = _words(entry, guild)
    spec = _spec(op)
    return ChangeText(
        group=group,
        title=title,
        now=now,
        after=after,
        why=metadata.get("reason", "") if metadata.get("source") == RECOMMENDED else "",
        detail=getattr(spec, "hint", "") or "",
        changes=entry.would_change,
        creates=entry.creates,
        blocked=entry.blocked,
        comparison=(entry.current, entry.proposed),
        read_failed=bool(entry.read_error) and entry.read_error != _DISABLED,
    )


async def describe_all(ops: list[SetupOperation], guild: Any) -> list[ChangeText]:
    """Compare every change with how the server is now. Reads only."""
    from services import setup_choices
    from services.setup_change_plan import UNKNOWN
    from services.setup_operations import is_preflight_enabled, preflight_operations

    if is_preflight_enabled() or any(setup_choices.handles(op) for op in ops):
        entries = await preflight_operations(ops, guild=guild)
    else:
        entries = [
            ChangePlanEntry(
                op,
                "",
                UNKNOWN,
                ChangeValue(value=op.value or op.target_id or op.resource_name),
                True,
                read_error=_DISABLED,
            )
            for op in ops
        ]
    texts = []
    for entry in entries:
        if entry.read_error:
            logger.warning(
                "setup change not compared: %s (%s)", entry.label, entry.read_error
            )
        texts.append(describe(entry, guild))
    return texts


__all__ = [
    "CANT_TELL",
    "NOT_SET",
    "ChangeText",
    "describe",
    "describe_all",
    "slot_words",
]
