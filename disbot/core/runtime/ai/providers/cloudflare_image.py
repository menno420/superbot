"""Cloudflare Workers AI adapter; two explicit, fixed-size model profiles."""

from __future__ import annotations

import base64
import binascii
import io
import json
import os
import re
from typing import Any

import aiohttp
from PIL import Image

from core.runtime import usage
from core.runtime.ai.image_contracts import IMAGE_SIDE, GeneratedImage, ImageProfile
from core.runtime.ai.providers.base import ProviderUnavailableError

_MODELS = {
    ImageProfile.QUICK: "@cf/black-forest-labs/flux-1-schnell",
    ImageProfile.QUALITY: "@cf/black-forest-labs/flux-2-klein-4b",
}
_MAX_IMAGE_BYTES = 6 * 1024 * 1024
_MAX_RESPONSE_BYTES = 9 * 1024 * 1024
_MAX_ERROR_BYTES = 64 * 1024
# HTTP 400 that is about our request, not about the words in it.
# https://developers.cloudflare.com/workers-ai/platform/errors/
_OUR_MISTAKE = frozenset({3003, 3039, 5004, 5007})


class CloudflareError(ProviderUnavailableError):
    """Cloudflare answered with an error. Holds its two numbers, never its text."""

    def __init__(self, http: int, code: int | None) -> None:
        super().__init__(f"Cloudflare HTTP {http} code {code or 'unknown'}")
        self.http = http
        self.code = code

    @property
    def about_the_words(self) -> bool:
        """It did not take this description, which may well be harmless.

        The code for that (seen as 3030) is not in Cloudflare's list, so this goes
        by what is left of HTTP 400.
        """
        return (
            self.http == 400 and self.code is not None and self.code not in _OUR_MISTAKE
        )


async def _error_code(response: aiohttp.ClientResponse) -> int | None:
    """The number of the first error in a refusal, or ``None``."""
    try:
        body = await response.content.read(_MAX_ERROR_BYTES)
        code = json.loads(body)["errors"][0]["code"]
    except (
        aiohttp.ClientError,
        TimeoutError,
        ValueError,
        KeyError,
        IndexError,
        TypeError,
    ):
        return None
    return code if type(code) is int else None


def _decode_image(body: bytes, model: str) -> GeneratedImage:
    """Validate the response and its actual pixels, not just its MIME prefix."""
    try:
        payload = json.loads(body)
        if payload["success"] is not True:
            raise ValueError("unsuccessful response")
        encoded = payload["result"]["image"]
        if not isinstance(encoded, str):
            raise ValueError("invalid image field")
        data = base64.b64decode(encoded, validate=True)
        if not 0 < len(data) <= _MAX_IMAGE_BYTES:
            raise ValueError("invalid image length")
        with Image.open(io.BytesIO(data)) as decoded:
            if decoded.size != (IMAGE_SIDE, IMAGE_SIDE) or decoded.format not in {
                "JPEG",
                "PNG",
            }:
                raise ValueError("unexpected image dimensions or format")
            mime = "image/jpeg" if decoded.format == "JPEG" else "image/png"
            decoded.verify()
        # verify() alone does not decode JPEG pixels or detect all truncations.
        with Image.open(io.BytesIO(data)) as decoded:
            decoded.load()
    except (
        ValueError,
        KeyError,
        TypeError,
        OSError,
        binascii.Error,
        Image.DecompressionBombError,
    ):
        raise ProviderUnavailableError("Cloudflare returned an invalid image") from None
    return GeneratedImage(data=data, mime=mime, model=model)


def _request_body(profile: ImageProfile, prompt: str) -> dict[str, Any]:
    if profile is ImageProfile.QUICK:
        # The Schnell API has a fixed 1024px output; the successful smoke
        # test used only prompt and four inference steps.
        return {"json": {"prompt": prompt, "steps": 4}}
    # Multipart, even for text-only Klein requests. Explicit MultipartWriter
    # avoids FormData silently choosing application/x-www-form-urlencoded.
    form = aiohttp.MultipartWriter("form-data")
    for key, value in {
        "prompt": prompt,
        "width": str(IMAGE_SIDE),
        "height": str(IMAGE_SIDE),
    }.items():
        part = form.append(value)
        part.set_content_disposition("form-data", name=key)
    return {"data": form}


class CloudflareImageProvider:
    """One bounded, non-retrying provider call per admitted image request."""

    @staticmethod
    def configured() -> bool:
        return bool(
            re.fullmatch(r"[a-fA-F0-9]{32}", os.getenv("CLOUDFLARE_ACCOUNT_ID", ""))
            and os.getenv("CLOUDFLARE_API_TOKEN", "").strip()
        )

    async def generate(self, profile: ImageProfile, prompt: str) -> GeneratedImage:
        if not self.configured():
            raise ProviderUnavailableError("Cloudflare credentials are not configured")
        model = _MODELS[profile]
        account = os.environ["CLOUDFLARE_ACCOUNT_ID"]
        url = f"https://api.cloudflare.com/client/v4/accounts/{account}/ai/run/{model}"
        headers = {"Authorization": f"Bearer {os.environ['CLOUDFLARE_API_TOKEN']}"}
        try:
            with usage.observe(
                "provider", f"image.{profile.value}", provider="cloudflare", model=model
            ) as observed:
                async with (
                    aiohttp.ClientSession(
                        timeout=aiohttp.ClientTimeout(total=30)
                    ) as session,
                    session.post(
                        url,
                        headers=headers,
                        allow_redirects=False,
                        **_request_body(profile, prompt),
                    ) as response,
                ):
                    observed.http_status(response.status)
                    if response.status != 200:
                        # Do not log bodies, URLs, credentials or provider exception text.
                        raise CloudflareError(
                            response.status, await _error_code(response)
                        )
                    observed.neuron_tenths = profile.reserved_tenths
                    body = bytearray()
                    async for chunk in response.content.iter_chunked(65536):
                        body.extend(chunk)
                        if len(body) > _MAX_RESPONSE_BYTES:
                            raise ProviderUnavailableError(
                                "Cloudflare response too large"
                            )
        except (aiohttp.ClientError, TimeoutError):
            raise ProviderUnavailableError("Cloudflare transport failed") from None
        return _decode_image(bytes(body), model)
