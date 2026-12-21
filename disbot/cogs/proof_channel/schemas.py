"""Proof-channel SubsystemSchema (Settings Phase 2 — Batch 4 pointer tail).

The settings audit §4 classified proof_channel "Setup/binding candidate;
command-managed — resource pointers documented for promotion but no
schema. Add binding/resource declarations before exposing." Before this
schema the cog resolved its channel **by the literal name** ``"proof"``
(`resources.resolve_channel(guild, name="proof")`) — invisible to the
binding/provisioning catalogues, setup readiness, and the Settings hub,
and unusable for any guild whose proof channel is named differently.

This declares the missing configuration (the Q-0064 / BTD6
``version_announce_channel`` pattern):

* **Binding** ``proof_channel`` — the channel prize-claim sessions
  manage. When bound it takes precedence; the name-based ``#proof``
  lookup stays as the compatibility fallback (read path:
  ``ProofChannelCog.get_proof_channel``). Write-path convergence is
  settings Phase 3 territory, as with every other legacy pointer lane.
* **Resource requirement** ``proof`` — OPTIONAL priority: prize
  sessions are a niche feature, so a missing channel is info-only in
  readiness, never a warning.
* **Settings** (version 2) — the giveaway switches: ``giveaways_enabled``
  (off by default), ``giveaway_grant_proof`` and ``giveaway_proof_minutes``
  (defaults and bounds in ``services/giveaway_config.py``).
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
from services import giveaway_service
from services.giveaway_config import (
    DEFAULT_ENABLED,
    DEFAULT_GRANT_PROOF,
    DEFAULT_PROOF_MINUTES,
    MAX_PROOF_MINUTES,
    MIN_PROOF_MINUTES,
)
from utils.settings_keys import (
    GIVEAWAY_GRANT_PROOF,
    GIVEAWAY_PROOF_MINUTES,
    GIVEAWAYS_ENABLED,
)

_CAPABILITY = "proof_channel.settings.configure"


PROOF_CHANNEL_BINDINGS: tuple[BindingSpec, ...] = (
    BindingSpec(
        name="proof_channel",
        kind=BindingKind.CHANNEL,
        required=False,
        hint=(
            "Channel used for prize-claim sessions (`+prize` / `timedprize` "
            "lock it to the winner). When bound it takes precedence over "
            "the legacy lookup of a channel literally named `proof`."
        ),
        capability_required=_CAPABILITY,
    ),
)


PROOF_CHANNEL_RESOURCE_REQUIREMENTS: tuple[ResourceRequirement, ...] = (
    ResourceRequirement(
        kind=ResourceKind.CHANNEL,
        intent="proof",
        provisioning=ProvisioningHint(
            priority=ProvisioningPriority.OPTIONAL,
            suggested_name="proof",
        ),
        binding_name="proof_channel",
        description=(
            "Channel where winners post proof and prize-claim sessions "
            "grant exclusive access. Optional — only guilds running "
            "prize events need it."
        ),
    ),
)


def _validate_bool(value: object) -> None:
    if not isinstance(value, bool):
        raise ValueError(f"expected bool, got {value!r}")


def _validate_proof_minutes(value: object) -> None:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"expected int, got {value!r}")
    if not (MIN_PROOF_MINUTES <= value <= MAX_PROOF_MINUTES):
        raise ValueError(f"must be between {MIN_PROOF_MINUTES} and {MAX_PROOF_MINUTES}")


async def _giveaways_change_note(guild_id: int, new_value: object) -> str | None:
    """Turning giveaways off stops new ones only — say what still runs."""
    if new_value:
        return None
    running = len(await giveaway_service.running_for_guild(guild_id))
    if not running:
        return None
    one = running == 1
    return (
        f"{running} giveaway{' is' if one else 's are'} still running and will be "
        f"drawn as planned. Use `/giveaway cancel` to stop {'it' if one else 'them'}."
    )


# Giveaways (services/giveaway_config.py holds the defaults and bounds).
PROOF_CHANNEL_SETTINGS: tuple[SettingSpec, ...] = (
    SettingSpec(
        name="giveaways_enabled",
        value_type=bool,
        default=DEFAULT_ENABLED,
        settings_key=GIVEAWAYS_ENABLED,
        capability_required=_CAPABILITY,
        hint=(
            "Lets staff (Manage Channels) run giveaways with /giveaway start: "
            "members click Enter, and the bot draws the winners when the time "
            "runs out. Off by default; turning it off stops new giveaways, not "
            "ones already running."
        ),
        validator=_validate_bool,
        change_note=_giveaways_change_note,
    ),
    SettingSpec(
        name="giveaway_grant_proof",
        value_type=bool,
        default=DEFAULT_GRANT_PROOF,
        settings_key=GIVEAWAY_GRANT_PROOF,
        capability_required=_CAPABILITY,
        hint=(
            "Give giveaway winners the proof channel when they are drawn (the "
            "same lock as +prize), so they can post there to claim the prize."
        ),
        validator=_validate_bool,
    ),
    SettingSpec(
        name="giveaway_proof_minutes",
        value_type=int,
        default=DEFAULT_PROOF_MINUTES,
        settings_key=GIVEAWAY_PROOF_MINUTES,
        capability_required=_CAPABILITY,
        hint=(
            "How long giveaway winners keep the proof channel, in minutes "
            f"({MIN_PROOF_MINUTES}–{MAX_PROOF_MINUTES}). 0 = until staff end "
            "it with -prize."
        ),
        validator=_validate_proof_minutes,
        input_hint="numeric_presets",
        presets=(0, 60, 1440),
    ),
)


PROOF_CHANNEL_CONFIG_SCHEMA = SubsystemSchema(
    subsystem="proof_channel",
    bindings=PROOF_CHANNEL_BINDINGS,
    settings=PROOF_CHANNEL_SETTINGS,
    resource_requirements=PROOF_CHANNEL_RESOURCE_REQUIREMENTS,
    version=2,
)


def register_schemas() -> None:
    """Register the proof-channel subsystem schema. Idempotent."""
    from core.runtime import subsystem_schema

    subsystem_schema.register(PROOF_CHANNEL_CONFIG_SCHEMA)


__all__ = [
    "PROOF_CHANNEL_BINDINGS",
    "PROOF_CHANNEL_CONFIG_SCHEMA",
    "PROOF_CHANNEL_RESOURCE_REQUIREMENTS",
    "PROOF_CHANNEL_SETTINGS",
    "register_schemas",
]
