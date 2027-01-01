"""Provider-neutral image request and result contracts."""

from dataclasses import dataclass, field
from enum import Enum

from core.runtime.ai.content_levels import PictureLevel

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


class ImageSource(str, Enum):
    MANUAL = "manual"
    ADVENTURE = "adventure"


@dataclass(frozen=True)
class ImageRequest:
    request_id: int
    guild_id: int | None
    user_id: int
    profile: ImageProfile
    prompt: str = field(repr=False)
    #: For a portrait: the member's own words. Set, they must describe a clearly
    #: invented character, or nothing is made.
    character: str = field(default="", repr=False)
    #: How rough a picture may be, and the channel that says so (``None``: the server).
    level: PictureLevel = PictureLevel.STANDARD
    channel_id: int | None = None


@dataclass(frozen=True)
class AdventureImageRequest:
    """Trusted committed adventure event; never constructed by a player prompt.

    The producer owns the persisted run and the scene publication guard. A story
    never returns to a scene, so run + scene + slot names one picture: it stays
    the same while players choose, on a second dispatch and after a restart.
    """

    guild_id: int
    run_id: int
    scene: str
    slot: str
    prompt: str = field(repr=False)
    profile: ImageProfile = ImageProfile.QUALITY
    level: PictureLevel = PictureLevel.STANDARD
    channel_id: int | None = None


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
    #: Why a request was ``blocked``: ``description``, ``fight``, ``person`` or ``picture``.
    #: ``maker`` with ``unavailable``: the picture maker did not take the description.
    refused: str | None = None
