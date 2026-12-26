"""Setup advice from an administrator's own description of the server.

:func:`can_ask` tells whether an outside AI would answer for this server at all, so
nobody types or approves something for nothing. :func:`suggest_from_approved` asks it,
with the text the person saw (:mod:`services.setup_advisor_payload`). Without an AI, or
without an answer, the built-in name rules suggest instead: they stay in the bot and
can not use a description.

This module imports only sibling services; the screens are in ``cogs/setup`` and
``views/setup/ai_review``.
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
        if draft.recommendations or not draft.dropped:
            return draft
        logger.warning("setup advice: nothing usable (%s)", "; ".join(draft.dropped))
    return await DeterministicAdvisor().suggest(approved.snapshot)


__all__ = ["can_ask", "suggest_from_approved"]
