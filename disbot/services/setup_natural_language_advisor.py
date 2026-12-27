"""Optional setup advice on selected public names only.

An unavailable provider or an unusable answer falls back to local name rules.
The legacy description never enters this service.
"""

from __future__ import annotations

import logging

from services import ai_gateway
from services.setup_advisor_payload import Approved
from services.setup_ai_advisor import OpenAISetupAdvisor, SetupAdvisor, build_advisor
from services.setup_plan import DeterministicAdvisor, SetupPlanDraft

logger = logging.getLogger("bot.services.setup_natural_language_advisor")


async def can_ask(guild_id: int) -> bool:
    """Whether an outside AI is set up, and switched on for this server."""
    if not isinstance(build_advisor(), OpenAISetupAdvisor):
        return False
    return await ai_gateway.would_answer(ai_gateway.AITask.SETUP_SUGGEST, guild_id)


async def suggest_from_approved(
    approved: Approved, *, advisor: SetupAdvisor | None = None
) -> SetupPlanDraft:
    """The AI's checked suggestions, or those of the name rules.

    ``draft.source`` says which of the two it is. *advisor* is for tests.
    """
    resolved = advisor if advisor is not None else build_advisor()
    if isinstance(resolved, OpenAISetupAdvisor):
        draft = await resolved.ask(approved)
        if draft.recommendations or draft.source == "deterministic":
            return draft
        logger.info("setup advice: no verified suggestions")
    return await DeterministicAdvisor().suggest(approved.snapshot)


__all__ = ["can_ask", "suggest_from_approved"]
