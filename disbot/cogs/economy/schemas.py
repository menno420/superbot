"""Economy subsystem schemas — Phase 1 reference migration.

Declares the guild config schema for the economy subsystem.  A
participation schema is intentionally deferred to Phase 2c-era follow-up
work: economy's per-user state today lives in the ``economy_balances``
table (game state, not platform participation), so participation
declarations would describe future opt-in flows (daily-reminder DMs,
shop digest preferences) rather than today's behavior.
"""

from __future__ import annotations

from core.runtime.resource_specs import (
    ProvisioningHint,
    ProvisioningPriority,
    ResourceKind,
    ResourceRequirement,
)
from core.runtime.subsystem_schema import (
    BindingKind,
    BindingSpec,
    SettingSpec,
    SubsystemSchema,
)

# ---------------------------------------------------------------------------
# Phase 1a — Guild config schema
# ---------------------------------------------------------------------------

ECONOMY_BINDINGS: tuple[BindingSpec, ...] = (
    BindingSpec(
        name="log_channel",
        kind=BindingKind.CHANNEL,
        required=False,
        hint=(
            "Choose a private staff channel for earnings, purchases and transfers. "
            "Logging pauses if other members can see it."
        ),
        capability_required="economy.settings.configure",
        label="Coins log",
    ),
)

# NOTE: the ``economy_log_channel`` scalar SettingSpec was retired in the
# P0-3 pointer-lane convergence (arc PR 2).  The log channel is a
# Discord-resource pointer and lives solely in the binding lane
# (``log_channel`` above); reads go through
# ``config_arbitration.get_economy_log_channel`` (binding-first), and
# writes go through ``BindingMutationPipeline`` (the ``!setlogchannel``
# command, the on-join auto-provision, and the setup wizard).  The legacy
# ``economy_log_channel`` KV remains readable as the arbitration rollback
# fallback.  See docs/planning/settings-pointer-lane-convergence-plan-2026-06-13.md.
ECONOMY_SETTINGS: tuple[SettingSpec, ...] = ()

ECONOMY_RESOURCE_REQUIREMENTS: tuple[ResourceRequirement, ...] = (
    ResourceRequirement(
        kind=ResourceKind.CHANNEL,
        intent="log_channel",
        provisioning=ProvisioningHint(
            priority=ProvisioningPriority.RECOMMENDED,
            suggested_name="economy-log",
            suggested_category="Staff",
        ),
        binding_name="log_channel",
        description=(
            "Operator-facing audit channel for economy mutations.  "
            "Recommended for any guild that runs the economy actively."
        ),
    ),
)

ECONOMY_CONFIG_SCHEMA = SubsystemSchema(
    subsystem="economy",
    bindings=ECONOMY_BINDINGS,
    settings=ECONOMY_SETTINGS,
    resource_requirements=ECONOMY_RESOURCE_REQUIREMENTS,
    version=1,
)


def register_schemas() -> None:
    """Register Phase 1 schemas for the economy subsystem."""
    from core.runtime import subsystem_schema

    subsystem_schema.register(ECONOMY_CONFIG_SCHEMA)


__all__ = [
    "ECONOMY_CONFIG_SCHEMA",
    "register_schemas",
]
