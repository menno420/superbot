"""Giveaway policy — the config read model for giveaways.

Giveaways belong to the ``proof_channel`` subsystem: the prize channel is
where winners claim their prize, so the giveaway settings sit next to it in
``!settings`` → Giveaways & Prizes. Canonical defaults and bounds live here and are
shared with the :class:`SettingSpec` declarations in
``cogs/proof_channel/schemas.py`` so a spec default and a policy default can
never drift. Top-level imports are stdlib only.
"""

from __future__ import annotations

from dataclasses import dataclass

SUBSYSTEM = "proof_channel"

# On since Q-0278: only staff can start one, so nothing shows until they do.
DEFAULT_ENABLED = True

# Winners get the proof channel (the same lock as ``+prize``) when drawn.
DEFAULT_GRANT_PROOF = True

# How long winners keep the proof channel, in minutes. 0 = until staff end
# the session with ``-prize`` (the plain ``+prize`` behaviour).
DEFAULT_PROOF_MINUTES = 60
MIN_PROOF_MINUTES = 0
MAX_PROOF_MINUTES = 10080  # a week

# Limits on one giveaway.
MIN_WINNERS = 1
MAX_WINNERS = 20
MIN_DURATION_SECONDS = 60
MAX_DURATION_SECONDS = 30 * 86400
MAX_PRIZE_LEN = 200
MAX_RUNNING_PER_GUILD = 25

GIVEAWAY_EMOJI = "\U0001f389"  # 🎉


@dataclass(frozen=True)
class GiveawayPolicy:
    """Resolved giveaway behaviour for one guild."""

    enabled: bool = DEFAULT_ENABLED
    grant_proof: bool = DEFAULT_GRANT_PROOF
    proof_minutes: int = DEFAULT_PROOF_MINUTES


async def load_policy(guild_id: int) -> GiveawayPolicy:
    """Load the effective :class:`GiveawayPolicy` for ``guild_id``."""
    from services.settings_resolution import resolve_value

    async def value(name: str, default: object) -> object:
        return await resolve_value(guild_id, SUBSYSTEM, name, default)

    minutes = await value("giveaway_proof_minutes", DEFAULT_PROOF_MINUTES)
    try:
        proof_minutes = int(minutes)  # type: ignore[call-overload]
    except (TypeError, ValueError):
        proof_minutes = DEFAULT_PROOF_MINUTES
    proof_minutes = max(MIN_PROOF_MINUTES, min(MAX_PROOF_MINUTES, proof_minutes))
    return GiveawayPolicy(
        enabled=bool(await value("giveaways_enabled", DEFAULT_ENABLED)),
        grant_proof=bool(await value("giveaway_grant_proof", DEFAULT_GRANT_PROOF)),
        proof_minutes=proof_minutes,
    )
