"""Service-layer shim for the AI gateway.

Cogs and services consume the AI gateway through this module — not
directly from :mod:`core.runtime.ai.gateway` — so the dependency
direction stays ``cogs → services → core/runtime``. Anything
exported here is provider-neutral and safe to import from any cog
or service.
"""

from __future__ import annotations

import logging
from collections.abc import Mapping

from core.runtime.ai.content_levels import PictureLevel, StoryMode
from core.runtime.ai.contracts import (
    AIDiagnosticsSnapshot,
    AIRequest,
    AIRequestContext,
    AIResponse,
    AIResponseMode,
    AIScope,
    AISuggestion,
    AISuggestionKind,
    AITask,
)
from core.runtime.ai.feature_flags import task_enabled
from core.runtime.ai.gateway import (
    AIGateway,
    _guild_ai_is_off,
    get_default_gateway,
)
from core.runtime.ai.image_contracts import (
    MAX_PROMPT_CHARS,
    AdventureImageRequest,
    GeneratedImage,
    ImageProfile,
    ImageRequest,
    ImageResult,
)
from core.runtime.ai.image_gateway import (
    ImageUsageReport,
    adventure_images_admitted,
    image_guild_admitted,
    image_usage_report,
)
from core.runtime.ai.providers.base import ToolHandler

logger = logging.getLogger("bot.services.ai_gateway")

__all__ = [
    "PictureLevel",
    "StoryMode",
    "AIDiagnosticsSnapshot",
    "AIGateway",
    "AIRequest",
    "AIRequestContext",
    "AIResponse",
    "AIResponseMode",
    "AIScope",
    "AISuggestion",
    "AISuggestionKind",
    "AITask",
    "execute",
    "get_default_gateway",
    "ImageProfile",
    "MAX_PROMPT_CHARS",
    "AdventureImageRequest",
    "GeneratedImage",
    "adventure_images_admitted",
    "ImageRequest",
    "ImageResult",
    "execute_image",
    "execute_adventure_image",
    "image_guild_admitted",
    "ImageUsageReport",
    "image_usage_report",
    "story_text_allowed",
    "task_enabled",
    "would_answer",
]


async def would_answer(task: AITask, guild_id: int) -> bool:
    """Whether a request for this server would reach an AI at all.

    For asking before somebody types or approves something. The gateway checks again.
    """
    return task_enabled(task) and not await _guild_ai_is_off(guild_id)


async def execute_image(request: ImageRequest) -> ImageResult:
    """Generate an image through the central gateway."""
    result = await get_default_gateway().execute_image(request)
    return await _still_allowed(request, result)


async def story_text_allowed(
    text: str, mode: StoryMode = StoryMode.STANDARD, *, deferred: bool = False
) -> bool:
    """Apply the channel's mode. A deferred caller must fail closed on timeout."""
    if deferred:
        return await get_default_gateway().story_text_allowed(text, mode, deferred=True)
    return await get_default_gateway().story_text_allowed(text, mode)


async def execute_adventure_image(request: AdventureImageRequest) -> ImageResult:
    """Service-only entry point; producer must validate the committed run event."""
    result = await get_default_gateway().execute_adventure_image(request)
    return await _still_allowed(request, result)


async def _still_allowed(
    request: ImageRequest | AdventureImageRequest, result: ImageResult
) -> ImageResult:
    """Nothing when an admin chose a tamer level while the picture was made."""
    from services.adventure.modes import picture_level

    if result.image is None or request.level is PictureLevel.GENTLE:
        return result
    try:
        now = await picture_level(request.guild_id or 0, request.channel_id)
        if request.level.rank <= now.rank:
            return result
    except Exception as exc:  # noqa: BLE001 — no answer is no
        logger.warning("picture level not read: %s", type(exc).__name__)
    return ImageResult("unavailable", latency_ms=result.latency_ms)


async def execute(
    request: AIRequest,
    *,
    tool_handlers: Mapping[str, ToolHandler] | None = None,
) -> AIResponse:
    """Run ``request`` through the default gateway.

    Convenience wrapper around ``get_default_gateway().execute(...)`` for
    callers that do not need to construct or replace the gateway instance
    themselves. ``tool_handlers`` is forwarded so callers can offer the
    model read-only tools (see :mod:`services.ai_tools`); it is ignored
    unless ``request.tools`` is set and ``AI_TOOLS_ENABLED`` is on.
    """
    return await get_default_gateway().execute(
        request,
        tool_handlers=tool_handlers,
    )
