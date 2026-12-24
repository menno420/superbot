"""Binary-media pipeline composed by AIGateway; no text-provider fallback."""

from __future__ import annotations

import asyncio
import base64
import logging
import os
import time

from config import is_platform_owner
from core.runtime.ai import redaction
from core.runtime.ai.feature_flags import image_generation_enabled
from core.runtime.ai.image_contracts import MAX_PROMPT_CHARS, ImageRequest, ImageResult
from core.runtime.ai.providers.cloudflare_image import CloudflareImageProvider
from core.runtime.ai.providers.openai_moderation import default_provider
from utils.db import ai as ai_db
from utils.db import ai_image_usage as usage

logger = logging.getLogger("bot.runtime.ai.image")


def pilot_admitted(guild_id: int | None, user_id: int) -> bool:
    """Only platform owners in the explicitly selected test guild for v1."""
    try:
        test_guild = int(os.getenv("AI_IMAGE_GENERATION_TEST_GUILD_ID", ""))
    except ValueError:
        return False
    return (
        image_generation_enabled()
        and test_guild > 0
        and guild_id == test_guild
        and is_platform_owner(user_id)
    )


class ImageGateway:
    """One typed image pipeline with bounded calls and durable accounting."""

    def __init__(self) -> None:
        self._provider = CloudflareImageProvider()

    async def execute(self, request: ImageRequest) -> ImageResult:
        if not image_generation_enabled():
            return ImageResult("disabled")
        if request.guild_id is None or not pilot_admitted(
            request.guild_id, request.user_id
        ):
            return ImageResult("pilot_only")
        prompt = request.prompt.strip()
        if not prompt or len(prompt) > MAX_PROMPT_CHARS:
            return ImageResult("invalid_prompt")
        if not self._provider.configured():
            return ImageResult("unavailable")
        # Fail closed on missing guild policy or reservation, before any
        # external call. The guild-level AI master switch is shared with text.
        try:
            policy = await asyncio.wait_for(ai_db.get_guild_policy(request.guild_id), 5)
            if not (policy or {}).get("enabled"):
                return ImageResult("guild_ai_off")
            reserved = await asyncio.wait_for(
                usage.reserve(
                    request_id=request.request_id,
                    guild_id=request.guild_id,
                    user_id=request.user_id,
                    profile=request.profile.value,
                    cost=request.profile.reserved_tenths,
                ),
                5,
            )
        except Exception as exc:
            logger.warning("image admission failed: %s", type(exc).__name__)
            return ImageResult("unavailable")
        if reserved != "reserved":
            return ImageResult(reserved)
        started = time.monotonic()
        status = "unavailable"
        image = None
        try:
            prompt = redaction.redact_text(prompt).value
            moderator = default_provider()
            if not await asyncio.wait_for(
                moderator.generation_allowed(text=prompt),
                timeout=15,
            ):
                status = "blocked"
            else:
                candidate = await asyncio.wait_for(
                    self._provider.generate(request.profile, prompt),
                    timeout=30,
                )
                encoded = base64.b64encode(candidate.data).decode("ascii")
                if await asyncio.wait_for(
                    moderator.generation_allowed(
                        image_url=f"data:{candidate.mime};base64,{encoded}",
                    ),
                    timeout=15,
                ):
                    image = candidate
                    status = "success"
                else:
                    status = "blocked"
        except Exception as exc:
            # Never include provider exception text or raw payloads in logs.
            logger.warning("image pipeline failed: %s", type(exc).__name__)
        finally:
            latency_ms = round((time.monotonic() - started) * 1000)
            try:
                await asyncio.wait_for(usage.settle(request.request_id, status), 5)
            except Exception as exc:
                # Reservation remains charged; do not deliver unrecorded success.
                logger.warning("image settlement failed: %s", type(exc).__name__)
                status, image = "unavailable", None
            logger.info(
                "image request profile=%s status=%s estimated_tenths=%d latency_ms=%d",
                request.profile.value,
                status,
                request.profile.reserved_tenths,
                latency_ms,
            )
        return ImageResult(status, image, latency_ms)
