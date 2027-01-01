"""An "enabled" setting is read where its feature runs, or says what goes on.

On 2026-12-21 a live test switched uwulock off and the locks kept rewriting
messages: the switch was read when a lock was made, not when one ran. "Something
reads this setting" (``test_settings_declared_vs_consumed_parity``) was true all
along. This test asks the sharper question, twice:

1. **Every switch has a gate.** Each bool setting named ``enabled`` or
   ``*_enabled`` is listed in :data:`GATES` with the function that decides on it.
   The function must still branch on it (or return it).
2. **Every way in is accounted for.** Each listener, loop and message stage of a
   feature with a switch is listed in :data:`WAYS_IN`: either the gate it goes
   through, or, in :data:`RUNS_ANYWAY`, why it runs with the switch off.

A new switch, listener, loop or stage fails until it is listed, which is the
moment to ask "what does this do when the switch is off?". Where members or staff
would notice something going on, :data:`SAYS_SO` pins the words in the setting's
help text.

The tables name code; they do not run it. The behaviour itself is tested next to
each feature.
"""

from __future__ import annotations

import ast
import importlib
from functools import lru_cache
from pathlib import Path

import pytest

_DISBOT = Path(__file__).resolve().parents[3] / "disbot"

# setting -> ((function, what it branches on), ...)
_AUTOMOD = "services/automod_service.py::evaluate"
_IMAGES = "services/image_moderation_service.py::_bucket_enabled"
_LOG = "services/server_logging_config.py::EventLoggingPolicy.category_enabled"
_WELCOME = "services/welcome_config.py::WelcomePolicy."
_SECURITY = "services/security_config.py::SecurityPolicy."
_AI_REPLY = "services/ai_natural_language_policy.py::resolve"
_REACTION = "services/reaction_role_service.py::handle_reaction_"

GATES: dict[str, tuple[tuple[str, str], ...]] = {
    "ai.ai_enabled": (
        ("core/runtime/ai/gateway.py::AIGateway.execute", "_guild_ai_is_off"),
        ("core/runtime/ai/gateway.py::_guild_ai_is_off", "enabled"),
        (_AI_REPLY, "enabled"),
    ),
    # ``resolve`` and the Channels page both ask this one function.
    "ai.ai_natural_language_enabled": (
        (
            "services/ai_natural_language_policy.py::_server_mode",
            "natural_language_enabled",
        ),
        (_AI_REPLY, "effective"),
    ),
    "ai.ai_memory_channel_scan_enabled": (
        ("services/ai_memory_service.py::gather_recent_turns", "scan_enabled"),
    ),
    "automod.enabled": (("cogs/automod/listener.py::process_message", "enabled"),),
    "automod.spam_enabled": ((_AUTOMOD, "spam_enabled"),),
    "automod.invites_enabled": ((_AUTOMOD, "invites_enabled"),),
    "automod.own_invites_enabled": (
        ("cogs/automod/listener.py::process_message", "own_invites_enabled"),
    ),
    "automod.caps_enabled": ((_AUTOMOD, "caps_enabled"),),
    "automod.mentions_enabled": ((_AUTOMOD, "mentions_enabled"),),
    "automod.cross_channel_spam_enabled": ((_AUTOMOD, "cross_channel_spam_enabled"),),
    "automod.duplicate_enabled": ((_AUTOMOD, "duplicate_enabled"),),
    "counters.enabled": (
        ("services/counter_config.py::CounterPolicy.active", "enabled"),
    ),
    # Unless one channel has a choice of its own, the switch decides.
    "cleanup.words_enabled": (
        ("services/message_filters.py::words_work_in", "server_on"),
    ),
    "image_moderation.enabled": (
        ("services/message_filters.py::pictures_work_in", "enabled"),
    ),
    # One function for the four: it reads f"{bucket}_enabled".
    "image_moderation.sexual_enabled": ((_IMAGES, "_enabled"),),
    "image_moderation.violence_enabled": ((_IMAGES, "_enabled"),),
    "image_moderation.harassment_enabled": ((_IMAGES, "_enabled"),),
    "image_moderation.hate_enabled": ((_IMAGES, "_enabled"),),
    "karma.enabled": (
        ("services/karma_service.py::give", "enabled"),
        ("cogs/karma_cog.py::KarmaCog.on_raw_reaction_add", "enabled"),
    ),
    "logging.enabled": (
        ("services/server_logging_config.py::EventLoggingPolicy.should_log", "enabled"),
        ("services/server_logging.py::log_event", "is_enabled"),
        ("services/server_logging.py::log_audit_event", "is_enabled"),
    ),
    "logging.messages_enabled": ((_LOG, "messages_enabled"),),
    "logging.members_enabled": ((_LOG, "members_enabled"),),
    "logging.roles_enabled": ((_LOG, "roles_enabled"),),
    "logging.moderation_enabled": ((_LOG, "moderation_enabled"),),
    "logging.channels_enabled": ((_LOG, "channels_enabled"),),
    "logging.server_enabled": ((_LOG, "server_enabled"),),
    "logging.voice_enabled": ((_LOG, "voice_enabled"),),
    "proof_channel.giveaways_enabled": (
        (
            "cogs/proof_channel/giveaways.py::GiveawayCommandsMixin._start_giveaway",
            "enabled",
        ),
    ),
    "role.reaction_roles_enabled": (
        (_REACTION + "add", "reaction_roles_enabled"),
        (_REACTION + "remove", "reaction_roles_enabled"),
    ),
    "security.enabled": (
        (_SECURITY + "raid_detection_on", "enabled"),
        (_SECURITY + "age_filter_on", "enabled"),
    ),
    "security.raid_enabled": ((_SECURITY + "raid_detection_on", "raid_enabled"),),
    "security.age_enabled": ((_SECURITY + "age_filter_on", "age_enabled"),),
    "swearjar.enabled": (
        ("cogs/swearjar/stage.py::SwearJarStage.process", "load_enabled"),
    ),
    "uwulock.enabled": (
        ("cogs/uwulock/stage.py::UwulockStage.process", "is_enabled"),
        ("services/uwulock_service.py::_lock", "enabled"),
        ("services/uwulock_service.py::end_all_if_off", "is_enabled"),
    ),
    "welcome.enabled": (
        (_WELCOME + "greet_on_join", "enabled"),
        (_WELCOME + "greet_on_leave", "enabled"),
        (_WELCOME + "assigns_entry_role", "enabled"),
        (_WELCOME + "dm_on_join", "enabled"),
    ),
    "welcome.join_enabled": ((_WELCOME + "greet_on_join", "join_enabled"),),
    "welcome.leave_enabled": ((_WELCOME + "greet_on_leave", "leave_enabled"),),
    "welcome.card_enabled": ((_WELCOME + "show_join_card", "card_enabled"),),
    "welcome.dm_enabled": ((_WELCOME + "dm_on_join", "dm_enabled"),),
}

# listener / loop / stage -> the switch whose gate it goes through
WAYS_IN: dict[str, str] = {
    "cogs/automod_cog.py::AutomodStage.process": "automod.enabled",
    "cogs/cleanup_cog.py::CleanupStage.process": "cleanup.words_enabled",
    "cogs/counters_cog.py::CountersCog._counter_sync_loop": "counters.enabled",
    "cogs/image_moderation_cog.py::ImageModerationStage.process": (
        "image_moderation.enabled"
    ),
    "cogs/karma_cog.py::KarmaCog.on_raw_reaction_add": "karma.enabled",
    "cogs/logging_cog.py::LoggingCog.on_message_delete": "logging.enabled",
    "cogs/logging_cog.py::LoggingCog.on_message_edit": "logging.enabled",
    "cogs/logging_cog.py::LoggingCog.on_member_join": "logging.enabled",
    "cogs/logging_cog.py::LoggingCog.on_member_remove": "logging.enabled",
    "cogs/logging_cog.py::LoggingCog.on_member_update": "logging.enabled",
    "cogs/logging_cog.py::LoggingCog.on_audit_log_entry_create": "logging.enabled",
    "cogs/logging_cog.py::LoggingCog.on_voice_state_update": "logging.enabled",
    "cogs/logging_cog.py::LoggingCog.on_raw_message_delete": "logging.enabled",
    "cogs/role_cog.py::RoleCog.on_raw_reaction_add": "role.reaction_roles_enabled",
    "cogs/role_cog.py::RoleCog.on_raw_reaction_remove": "role.reaction_roles_enabled",
    "cogs/security_cog.py::SecurityCog.on_member_join": "security.enabled",
    "cogs/swearjar/stage.py::SwearJarStage.process": "swearjar.enabled",
    "cogs/uwulock/stage.py::UwulockStage.process": "uwulock.enabled",
    "cogs/welcome_cog.py::WelcomeCog.on_member_join": "welcome.enabled",
    "cogs/welcome_cog.py::WelcomeCog.on_member_remove": "welcome.enabled",
}

# listener / loop / stage -> why it runs with the feature's switch off
RUNS_ANYWAY: dict[str, str] = {
    "cogs/ai_cog.py::AICog.on_raw_message_delete": "discard deleted context even while chat is off",
    "cogs/ai_cog.py::AICog.on_raw_bulk_message_delete": "discard bulk-deleted context even while chat is off",
    "cogs/ai_cog.py::AICog.on_raw_message_edit": "invalidate stale text and upload references even while chat is off",
    "cogs/cleanup_cog.py::Cleanup.on_guild_remove": (
        "forgets the word list of a server the bot left"
    ),
    "cogs/proof_channel_cog.py::ProofChannelCog.on_ready": (
        "after a restart: unlocks #proof and finishes giveaways already running"
    ),
    "cogs/role_cog.py::RoleCog.on_raw_message_delete": "detach missing menu posts even while role assignment is off",
    "cogs/role_cog.py::RoleCog.on_raw_bulk_message_delete": "detach missing menu posts even while role assignment is off",
    "cogs/role_cog.py::RoleCog.role_check": "time roles, not reaction roles",
    "cogs/role_cog.py::RoleCog.on_member_update": "role menu counts are independent of reaction roles",
    "cogs/role_cog.py::RoleCog.on_raw_member_remove": "remembers departures for every role surface",
    "cogs/role_cog.py::RoleCog.on_member_remove": "role menu counts are independent of reaction roles",
    "cogs/role_cog.py::RoleCog.on_guild_role_create": "repair published menu labels after a delayed role cache update",
    "cogs/role_cog.py::RoleCog.on_guild_role_update": "menu labels follow renames independently of reaction roles",
    "cogs/role_cog.py::RoleCog.on_guild_role_delete": "role menu counts are independent of reaction roles",
    "cogs/role_cog.py::RoleCog.on_guild_available": "role menu counts are independent of reaction roles",
    "cogs/role_cog.py::RoleCog.on_member_join": "time roles, not reaction roles",
    "cogs/uwulock_cog.py::UwulockCog.on_ready": (
        "after a restart: ends every lock where uwulock is off"
    ),
}

# setting -> words its help text needs, because something goes on when it is off
SAYS_SO: dict[str, str] = {
    "ai.ai_enabled": "suggestions then come from the built-in rules",
    "ai.ai_natural_language_enabled": "keeps that mode when this is off",
    "counters.enabled": "keeps the last count",
    "karma.enabled": "points already given stay visible",
    "logging.enabled": "public moderation log has its own channel",
    "logging.moderation_enabled": "own actions still get their own log card",
    "proof_channel.giveaways_enabled": "not ones already running",
    "role.reaction_roles_enabled": "role menus are unaffected",
    "security.enabled": "already set still lifts on time",
}


def _switches() -> dict[str, str]:
    """``{"subsystem.name": help text}`` for every on/off switch."""
    from core.runtime.subsystem_schema import all_schemas

    for path in sorted((_DISBOT / "cogs").glob("*/schemas.py")):
        module = importlib.import_module(f"cogs.{path.parent.name}.schemas")
        register = getattr(module, "register_schemas", None)
        if register is not None:
            register()  # idempotent
    return {
        f"{subsystem}.{spec.name}": " ".join((spec.hint or "").split())
        for subsystem, schema in all_schemas().items()
        for spec in schema.settings
        if spec.value_type is bool
        and (spec.name == "enabled" or spec.name.endswith("_enabled"))
    }


@lru_cache(maxsize=None)
def _functions(rel: str) -> dict[str, ast.AST]:
    """``{"name" or "Class.name": node}`` for one file under disbot/."""
    found: dict[str, ast.AST] = {}
    for node in ast.parse((_DISBOT / rel).read_text(encoding="utf-8")).body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            found[node.name] = node
        elif isinstance(node, ast.ClassDef):
            for item in node.body:
                if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    found[f"{node.name}.{item.name}"] = item
    return found


def _names(node: ast.AST) -> set[str]:
    out: set[str] = set()
    for part in ast.walk(node):
        if isinstance(part, ast.Name):
            out.add(part.id)
        elif isinstance(part, ast.Attribute):
            out.add(part.attr)
        elif isinstance(part, ast.Constant) and isinstance(part.value, str):
            out.add(part.value)
    return out


def _decided_on(function: ast.AST) -> set[str]:
    """Every name the function branches on or returns."""
    out: set[str] = set()
    for node in ast.walk(function):
        if isinstance(node, (ast.If, ast.IfExp)):
            out |= _names(node.test)
        elif isinstance(node, ast.Return) and node.value is not None:
            out |= _names(node.value)
    return out


def _ways_in(subsystems: set[str]) -> set[str]:
    """Every listener, loop and message stage these features have."""
    found: set[str] = set()
    for sub in subsystems:
        files = [_DISBOT / "cogs" / f"{sub}_cog.py"]
        files += sorted((_DISBOT / "cogs" / sub).glob("*.py"))
        for path in files:
            if not path.exists():
                continue
            rel = path.relative_to(_DISBOT).as_posix()
            for name, node in _functions(rel).items():
                marks = {
                    ast.unparse(d.func if isinstance(d, ast.Call) else d)
                    for d in node.decorator_list  # type: ignore[attr-defined]
                }
                is_hook = any(m.endswith((".listener", "tasks.loop")) for m in marks)
                if is_hook or name.endswith("Stage.process"):
                    found.add(f"{rel}::{name}")
    return found


def test_every_switch_names_its_gate() -> None:
    declared = set(_switches())
    assert declared == set(GATES), (
        "An on/off setting and GATES disagree. For a new one, find where the "
        "feature runs, read the setting there, and list that function. "
        f"Not listed: {sorted(declared - set(GATES))}; "
        f"no longer a setting: {sorted(set(GATES) - declared)}"
    )


@pytest.mark.parametrize("setting", sorted(GATES))
def test_the_gate_still_decides_on_the_switch(setting: str) -> None:
    for where, name in GATES[setting]:
        rel, function = where.split("::")
        node = _functions(rel).get(function)
        assert node is not None, f"{setting}: {where} is gone; name the new gate"
        assert name in _decided_on(node), (
            f"{setting}: {where} no longer branches on {name!r}. With the switch "
            "off, does the feature still run?"
        )


def test_every_way_in_is_accounted_for() -> None:
    found = _ways_in({setting.split(".")[0] for setting in GATES})
    listed = set(WAYS_IN) | set(RUNS_ANYWAY)
    assert found == listed, (
        "A feature with an on/off setting gained or lost a listener, loop or "
        "message stage. Put a new one in WAYS_IN with the switch it checks, or in "
        "RUNS_ANYWAY with the reason it runs when the feature is off. "
        f"Not listed: {sorted(found - listed)}; gone: {sorted(listed - found)}"
    )
    assert not set(WAYS_IN) & set(RUNS_ANYWAY)
    assert set(WAYS_IN.values()) <= set(GATES)


@pytest.mark.parametrize("setting", sorted(SAYS_SO))
def test_the_help_text_says_what_goes_on(setting: str) -> None:
    assert SAYS_SO[setting] in _switches()[setting]
