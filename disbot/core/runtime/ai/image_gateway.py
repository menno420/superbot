"""Binary-media pipeline composed by AIGateway; no text-provider fallback."""

from __future__ import annotations

import asyncio
import base64
import logging
import os
import re
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field

from core.runtime import usage as meter
from core.runtime.ai import image_budget, redaction
from core.runtime.ai.feature_flags import (
    adventure_image_generation_enabled,
    image_generation_enabled,
)
from core.runtime.ai.image_contracts import (
    MAX_PROMPT_CHARS,
    AdventureImageRequest,
    ImageProfile,
    ImageRequest,
    ImageResult,
    ImageSource,
)
from core.runtime.ai.providers.base import ProviderUnavailableError
from core.runtime.ai.providers.cloudflare_image import (
    CloudflareError,
    CloudflareImageProvider,
)
from core.runtime.ai.providers.openai_moderation import (
    PictureVerdict,
    default_provider,
)
from utils.db import ai as ai_db
from utils.db import ai_image_usage as usage

logger = logging.getLogger("bot.runtime.ai.image")

_KEY_PART = re.compile(r"[a-z0-9_-]{1,48}")
# Only explicit moving-output requests. A video game poster or storyboard
# remains a valid still. Do this before reserving a member's image.
_MOTION_REQUEST = re.compile(
    r"^(?:please\s+)?(?:(?:can|could|would) you\s+|(?:kun|kan) je\s+)?"
    r"(?:(?:make|generate|create|render|maak|genereer)(?: (?:me|voor mij))?\s+)?"
    r"(?:(?:an?|een)\s+)?(?:(?:short|animated|looping|korte?|bewegende?|"
    r"geanimeerde?|\d+[- ]?(?:s|seconds?|seconden))\s+)*"
    r"(?:video(?:clip)?|animation|gif|filmpje|animatie)"
    r"(?:[.!?]?\s*$|\s*[:,-]|\s+(?:of|showing|about|with|where|van|met|over|waarin)\b)",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class ImageUsageReport:
    """Neurons reserved by the whole bot, next to the budget they count for."""

    budget: image_budget.ImageBudget
    today: int
    today_manual: int
    today_adventure: int
    today_images: int
    month: int
    month_images: int


def _cause(exc: Exception) -> str:
    """What went wrong, for the log: never a provider's own text or a payload."""
    name = type(exc).__name__
    if isinstance(exc, ProviderUnavailableError):
        return f"{name} ({exc})"  # these texts are written in this repository
    http = getattr(exc, "status_code", None)
    return f"{name} (HTTP {http})" if type(http) is int else name


async def image_usage_report() -> ImageUsageReport:
    """Today's and this month's use; raises when the ledger cannot be read."""
    used = await asyncio.wait_for(usage.totals(), 5)
    return ImageUsageReport(
        budget=image_budget.current(),
        today=round(used["today"] / 10),
        today_manual=round(used["today_manual"] / 10),
        today_adventure=round(used["today_adventure"] / 10),
        today_images=used["today_images"],
        month=round(used["month"] / 10),
        month_images=used["month_images"],
    )


def image_guild_admitted(guild_id: int | None) -> bool:
    """Global opt-in, guild context and optional test-guild restriction."""
    if not image_generation_enabled() or guild_id is None or guild_id <= 0:
        return False
    raw = os.getenv("AI_IMAGE_GENERATION_TEST_GUILD_ID", "").strip()
    if not raw:
        return True
    try:
        test_guild = int(raw)
    except ValueError:
        return False
    return test_guild == guild_id


def adventure_images_admitted(guild_id: int | None) -> bool:
    """Whether adventures in this server may make and show pictures."""
    return adventure_image_generation_enabled() and image_guild_admitted(guild_id)


@dataclass(frozen=True)
class _ImageJob:
    key: str
    guild_id: int
    user_id: int | None
    source: ImageSource
    profile: ImageProfile
    prompt: str = field(repr=False)
    character: str = field(default="", repr=False)


class ImageGateway:
    """One typed image pipeline with bounded calls and durable accounting."""

    def __init__(
        self,
        make_believe: Callable[[str, int], Awaitable[bool]] | None = None,
        invented: Callable[[str, int], Awaitable[bool]] | None = None,
    ) -> None:
        """``make_believe`` says whether a description is a fantasy fight (Q-0281).

        ``invented`` says whether a portrait is of a clearly made-up character.
        """
        self._make_believe = make_believe
        self._invented = invented
        self._provider = CloudflareImageProvider()
        self._slots = asyncio.Semaphore(usage.MAX_CONCURRENT)
        self._queued = 0

    async def execute(self, request: ImageRequest) -> ImageResult:
        if not image_generation_enabled():
            return ImageResult("disabled")
        if request.guild_id is None or not image_guild_admitted(request.guild_id):
            return ImageResult("guild_restricted")
        if request.request_id <= 0 or request.user_id <= 0:
            return ImageResult("invalid_request")
        return await self._queued_execute(
            _ImageJob(
                f"manual:{request.request_id}",
                request.guild_id,
                request.user_id,
                ImageSource.MANUAL,
                request.profile,
                request.prompt,
                request.character,
            ),
        )

    async def execute_adventure(self, request: AdventureImageRequest) -> ImageResult:
        """Only trusted, committed Adventure events enter the reserved budget."""
        if not adventure_image_generation_enabled():
            return ImageResult("disabled")
        if not image_guild_admitted(request.guild_id):
            return ImageResult("guild_restricted")
        if (
            request.run_id <= 0
            or _KEY_PART.fullmatch(request.scene) is None
            or _KEY_PART.fullmatch(request.slot) is None
        ):
            return ImageResult("invalid_request")
        key = f"adventure:{request.guild_id}:{request.run_id}:{request.scene}:{request.slot}"
        return await self._queued_execute(
            _ImageJob(
                key,
                request.guild_id,
                None,
                ImageSource.ADVENTURE,
                request.profile,
                request.prompt,
            ),
        )

    async def _queued_execute(self, job: _ImageJob) -> ImageResult:
        manual = job.source is ImageSource.MANUAL
        scope = meter.Scope(
            meter.identity("discord", job.key.removeprefix("manual:"))
            if manual
            else meter.identity("scene", job.key),
            job.guild_id,
            "member" if manual else "system",
        )
        with (
            meter.bind(scope),
            meter.observe(
                "task", f"image.{job.source.value}.{job.profile.value}"
            ) as observed,
        ):
            result = await self._queue(job)
            if result.status == "blocked":
                observed.outcome = "blocked"
            elif result.status == "duplicate":
                observed.outcome = "duplicate"
            elif result.status in ("unavailable", "busy"):
                observed.outcome = "unavailable"
            elif result.status != "success":
                observed.outcome = "denied"
            return result

    async def _queue(self, job: _ImageJob) -> ImageResult:
        """Small shared FIFO wait queue, backed by DB-wide concurrency leases."""
        if self._queued >= 8:
            return ImageResult("busy")
        self._queued += 1
        acquired = False
        try:
            try:
                await asyncio.wait_for(self._slots.acquire(), 20)
                acquired = True
            except asyncio.TimeoutError:
                return ImageResult("busy")
            return await self._execute_job(job)
        finally:
            if acquired:
                self._slots.release()
            self._queued -= 1

    async def _passes(
        self, verdict: PictureVerdict, description: str, guild_id: int
    ) -> bool:
        """Plain violence passes only for a make-believe fight; no answer is no."""
        if verdict is not PictureVerdict.FIGHT:
            return verdict is PictureVerdict.FINE
        return self._make_believe is not None and await self._make_believe(
            description, guild_id
        )

    async def _execute_job(self, job: _ImageJob) -> ImageResult:
        # A queued job rechecks the switches after waiting, before any provider.
        if not image_guild_admitted(job.guild_id):
            return ImageResult("disabled")
        if (
            job.source is ImageSource.ADVENTURE
            and not adventure_image_generation_enabled()
        ):
            return ImageResult("disabled")
        prompt = job.prompt.strip()
        if not prompt or len(prompt) > MAX_PROMPT_CHARS:
            return ImageResult("invalid_prompt")
        if job.source is ImageSource.MANUAL and _MOTION_REQUEST.match(prompt):
            return ImageResult("motion_unsupported")
        if not self._provider.configured():
            return ImageResult("unavailable")
        # Fail closed on missing guild policy or reservation, before any
        # external call. The guild-level AI master switch is shared with text.
        try:
            policy = await asyncio.wait_for(ai_db.get_guild_policy(job.guild_id), 5)
            if not (policy or {}).get("enabled"):
                return ImageResult("guild_ai_off")
            reserved = await asyncio.wait_for(
                usage.reserve(
                    request_key=job.key,
                    guild_id=job.guild_id,
                    user_id=job.user_id,
                    source=job.source.value,
                    profile=job.profile.value,
                    cost=job.profile.reserved_tenths,
                    limits=image_budget.current().limits(job.source.value),
                ),
                5,
            )
        except Exception as exc:
            logger.warning("image admission failed: %s", type(exc).__name__)
            return ImageResult("unavailable")
        # Only the existing transaction admits a job. Record its decision once.
        if reserved in {
            "monthly_limit",
            "daily_limit",
            "source_limit",
            "member_limit",
            "server_limit",
            "busy",
            "duplicate",
        }:
            meter.record(
                "budget",
                "image." + reserved,
                "duplicate" if reserved == "duplicate" else "denied",
            )
        elif reserved == "reserved":
            meter.record("budget", "image.admitted", unique=True)
        if reserved != "reserved":
            return ImageResult(reserved)
        started = time.monotonic()
        status = "unavailable"
        image = None
        refused = None
        step = "description check"
        try:
            prompt = redaction.redact_text(prompt).value
            moderator = default_provider()
            before = await asyncio.wait_for(
                moderator.picture_verdict(text=prompt),
                timeout=15,
            )
            if not await self._passes(before, prompt, job.guild_id):
                status = "blocked"
                refused = "fight" if before is PictureVerdict.FIGHT else "description"
            elif job.character and not (
                self._invented is not None
                and await self._invented(job.character, job.guild_id)
            ):
                status, refused = "blocked", "person"
            else:
                step = "picture maker"
                candidate = await asyncio.wait_for(
                    self._provider.generate(job.profile, prompt),
                    timeout=30,
                )
                step = "picture check"
                encoded = base64.b64encode(candidate.data).decode("ascii")
                after = await asyncio.wait_for(
                    moderator.picture_verdict(
                        image_url=f"data:{candidate.mime};base64,{encoded}",
                    ),
                    timeout=15,
                )
                if (
                    after is before  # the description was judged already
                    or await self._passes(after, prompt, job.guild_id)
                ):
                    image = candidate
                    status = "success"
                else:
                    status, refused = "blocked", "picture"
        except Exception as exc:
            if isinstance(exc, CloudflareError) and exc.about_the_words:
                refused = "maker"
            logger.warning("image pipeline failed at the %s: %s", step, _cause(exc))
        finally:
            latency_ms = round((time.monotonic() - started) * 1000)
            try:
                await asyncio.wait_for(usage.settle(job.key, status), 5)
            except Exception as exc:
                # Reservation remains charged; do not deliver unrecorded success.
                logger.warning("image settlement failed: %s", type(exc).__name__)
                status, image, refused = "unavailable", None, None
            logger.info(
                "image request source=%s profile=%s status=%s estimated_tenths=%d latency_ms=%d",
                job.source.value,
                job.profile.value,
                status,
                job.profile.reserved_tenths,
                latency_ms,
            )
        return ImageResult(status, image, latency_ms, refused)
