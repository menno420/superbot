"""The image budget: safe defaults, changed only by bounded variables.

Amounts are Cloudflare neurons. A value that is missing, unreadable or outside
its bounds keeps the default, so a typing mistake can never raise the spending.
The defaults fit in Cloudflare's free 10,000 neurons a day.
"""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass

from utils.db.ai_image_usage import Limits

logger = logging.getLogger("bot.runtime.ai.image_budget")

DEFAULT_DAILY = 9_000
DEFAULT_MANUAL = 6_000
DEFAULT_ADVENTURE = 3_000
# The longest month at the default daily budget: a ceiling that changes nothing
# until somebody raises the daily budget.
DEFAULT_MONTHLY = 31 * DEFAULT_DAILY
DEFAULT_MEMBER_IMAGES = 10
DEFAULT_SERVER_PERCENT = 50

MAX_DAILY = 100_000
MAX_MONTHLY = 1_000_000


@dataclass(frozen=True)
class ImageBudget:
    """What may be reserved, in neurons, and which variables were refused."""

    daily: int
    manual: int
    adventure: int
    monthly: int
    member_images: int
    server_percent: int
    refused: tuple[str, ...] = ()

    def of(self, source: str) -> int:
        return {"manual": self.manual, "adventure": self.adventure}[source]

    def server_share(self, source: str) -> int:
        """What one server may use of a source's daily budget."""
        return self.of(source) * self.server_percent // 100

    def limits(self, source: str) -> Limits:
        """The same limits in the ledger's tenths of a neuron."""
        return Limits(
            monthly=self.monthly * 10,
            daily=self.daily * 10,
            source=self.of(source) * 10,
            server=self.server_share(source) * 10,
            member_jobs=self.member_images,
        )


def current() -> ImageBudget:
    """Read the variables now, so tests and a restart need no reload."""
    refused: list[str] = []

    def bounded(name: str, raw: str, default: int, low: int, high: int) -> int:
        text = raw.strip()
        if not text:
            return default
        if text.isascii() and text.isdigit() and len(text) <= 9:
            value = int(text)
            if low <= value <= high:
                return value
        refused.append(name)
        logger.warning("%s must be a number from %d to %d", name, low, high)
        return default

    return ImageBudget(
        daily=bounded(
            "AI_IMAGE_DAILY_NEURONS",
            os.getenv("AI_IMAGE_DAILY_NEURONS", ""),
            DEFAULT_DAILY,
            0,
            MAX_DAILY,
        ),
        manual=bounded(
            "AI_IMAGE_MANUAL_DAILY_NEURONS",
            os.getenv("AI_IMAGE_MANUAL_DAILY_NEURONS", ""),
            DEFAULT_MANUAL,
            0,
            MAX_DAILY,
        ),
        adventure=bounded(
            "AI_IMAGE_ADVENTURE_DAILY_NEURONS",
            os.getenv("AI_IMAGE_ADVENTURE_DAILY_NEURONS", ""),
            DEFAULT_ADVENTURE,
            0,
            MAX_DAILY,
        ),
        monthly=bounded(
            "AI_IMAGE_MONTHLY_NEURONS",
            os.getenv("AI_IMAGE_MONTHLY_NEURONS", ""),
            DEFAULT_MONTHLY,
            0,
            MAX_MONTHLY,
        ),
        member_images=bounded(
            "AI_IMAGE_MEMBER_DAILY_IMAGES",
            os.getenv("AI_IMAGE_MEMBER_DAILY_IMAGES", ""),
            DEFAULT_MEMBER_IMAGES,
            0,
            100,
        ),
        server_percent=bounded(
            "AI_IMAGE_SERVER_SHARE_PERCENT",
            os.getenv("AI_IMAGE_SERVER_SHARE_PERCENT", ""),
            DEFAULT_SERVER_PERCENT,
            10,
            100,
        ),
        refused=tuple(refused),
    )
