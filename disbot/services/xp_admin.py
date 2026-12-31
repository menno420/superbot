"""Staff XP grants, with their entry in the shared audit trail.

``xp_service.award`` is also the path of ordinary chat and work XP, so it does
not record anything for staff. A grant a person makes by hand is a staff action:
it goes through here, so the log says who gave what to whom.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from services import xp_service
from services.audit_events import emit_audit_action


async def grant(
    *,
    guild_id: int,
    user_id: int,
    amount: int,
    actor_id: int,
    source: str,
) -> xp_service.XpAward:
    """Give XP by hand; record it only after the grant is committed."""
    result = await xp_service.award(
        guild_id=guild_id, user_id=user_id, amount=amount, source=source
    )
    await emit_audit_action(
        mutation_id=str(uuid.uuid4()),
        subsystem="xp",
        mutation_type="grant_xp",
        target=f"member:{user_id}",
        scope="guild",
        guild_id=guild_id,
        prev_value=f"{result.new_xp - amount} XP",
        new_value=f"{result.new_xp} XP (+{amount})",
        actor_id=actor_id,
        actor_type="admin",
        occurred_at=datetime.now(tz=timezone.utc),
    )
    return result


__all__ = ["grant"]
