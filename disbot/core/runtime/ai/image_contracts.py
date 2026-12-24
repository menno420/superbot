"""Provider-neutral image request and result contracts."""

from dataclasses import dataclass, field
from enum import Enum

MAX_PROMPT_CHARS = 2048
IMAGE_SIDE = 1024


class ImageProfile(str, Enum):
    QUICK = "quick"
    QUALITY = "quality"

    @property
    def reserved_tenths(self) -> int:
        # Published Cloudflare neuron rates for one 1024x1024 output.
        # Schnell: 4 tiles x 4.8 + 4 steps x 9.6. Klein: 4 x 26.05.
        return {self.QUICK: 576, self.QUALITY: 1042}[self]


@dataclass(frozen=True)
class ImageRequest:
    request_id: int
    guild_id: int | None
    user_id: int
    profile: ImageProfile
    prompt: str = field(repr=False)


@dataclass(frozen=True)
class GeneratedImage:
    data: bytes = field(repr=False)
    mime: str
    model: str

    @property
    def extension(self) -> str:
        return "jpg" if self.mime == "image/jpeg" else "png"


@dataclass(frozen=True)
class ImageResult:
    status: str
    image: GeneratedImage | None = None
    latency_ms: int | None = None
