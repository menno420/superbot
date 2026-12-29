"""Both image modes, strict response parsing, and fail-closed admission."""

import asyncio
import base64
import io
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
from PIL import Image

from core.runtime.ai import image_budget, image_gateway as module
from core.runtime.ai.image_contracts import AdventureImageRequest, GeneratedImage, ImageProfile, ImageRequest
from core.runtime.ai.providers import cloudflare_image as cf
from core.runtime.ai.providers.base import ProviderUnavailableError
from core.runtime.ai.providers.openai_moderation import OpenAIModerationProvider, PictureVerdict
from services import ai_gateway


def image_bytes(fmt="JPEG", size=(1024, 1024)):
    stream = io.BytesIO()
    Image.new("RGB", size, (20, 40, 60)).save(stream, format=fmt)
    return stream.getvalue()


def body(data):
    return json.dumps({
        "success": True, "result": {"image": base64.b64encode(data).decode()},
    }).encode()


@pytest.mark.parametrize("fmt,mime", [("JPEG", "image/jpeg"), ("PNG", "image/png")])
def test_image_validation(fmt, mime):
    data = image_bytes(fmt)
    parsed = cf._decode_image(body(data), "test")
    assert parsed == GeneratedImage(data, mime, "test")


@pytest.mark.parametrize("response", [
    b"not-json",
    b'{"success":false,"result":{"image":"AAAA"}}',
    b'{"success":true,"result":{"image":"!!"}}',
    b'{"success":true,"result":{}}',
    b'{"success":true,"result":{"image":123}}',
    body(b"fake image"),
    body(image_bytes(size=(16, 16))),
    body(image_bytes()[:100]),
    body(image_bytes("GIF")),
])
def test_invalid_image_is_rejected(response):
    with pytest.raises(ProviderUnavailableError):
        cf._decode_image(response, "test")


class Writer:
    def __init__(self):
        self.parts = []

    async def write(self, data):
        self.parts.append(data)


async def test_quick_and_quality_wire_formats():
    prompt = "A moonlit library, café windows"
    assert cf._request_body(ImageProfile.QUICK, prompt) == {
        "json": {"prompt": prompt, "steps": 4},
    }
    form = cf._request_body(ImageProfile.QUALITY, prompt)["data"]
    assert form.headers["Content-Type"].startswith("multipart/form-data; boundary=")
    writer = Writer()
    await form.write(writer)
    wire = b"".join(writer.parts)
    for key in ("prompt", "width", "height"):
        assert f'name="{key}"'.encode() in wire
    assert prompt.encode() in wire
    assert wire.count(b"1024") == 2
    assert b'name="steps"' not in wire
    assert ImageProfile.QUICK.reserved_tenths == 576
    assert ImageProfile.QUALITY.reserved_tenths == 1042


@pytest.fixture
def cloudflare(monkeypatch):
    monkeypatch.setenv("CLOUDFLARE_ACCOUNT_ID", "a" * 32)
    monkeypatch.setenv("CLOUDFLARE_API_TOKEN", "test-secret")
    response = MagicMock(status=200)

    async def chunks(_size):
        data = body(image_bytes())
        yield data[:30]
        yield data[30:]

    response.content.iter_chunked.side_effect = chunks
    session = MagicMock()
    session.__aenter__.return_value = session
    session.post.return_value.__aenter__.return_value = response
    factory = MagicMock(return_value=session)
    monkeypatch.setattr(cf.aiohttp, "ClientSession", factory)
    return response, session, factory


@pytest.mark.parametrize("profile,model", [
    (ImageProfile.QUICK, "flux-1-schnell"),
    (ImageProfile.QUALITY, "flux-2-klein-4b"),
])
async def test_provider_dispatch(cloudflare, profile, model):
    _, session, _ = cloudflare
    result = await cf.CloudflareImageProvider().generate(profile, "library")
    assert result.model.endswith(model)
    url = session.post.call_args.args[0]
    assert url.endswith(f"/ai/run/@cf/black-forest-labs/{model}")
    assert session.post.call_args.kwargs["allow_redirects"] is False
    assert session.post.call_args.kwargs["headers"]["Authorization"] == "Bearer test-secret"
    assert session.post.call_count == 1


@pytest.mark.parametrize("status", [301, 401, 403, 429, 500])
async def test_http_failure_not_retried(cloudflare, status):
    response, session, _ = cloudflare
    response.status = status
    with pytest.raises(ProviderUnavailableError, match=str(status)):
        await cf.CloudflareImageProvider().generate(ImageProfile.QUICK, "library")
    assert session.post.call_count == 1
    response.content.iter_chunked.assert_not_called()


@pytest.mark.parametrize(("http", "answer", "code", "about_the_words"), [
    (400, b'{"errors":[{"message":"secret words","code":3030}]}', 3030, True),
    (400, b'{"errors":[{"code":5004}]}', 5004, False),
    (429, b'{"errors":[{"code":3036}]}', 3036, False),
    (400, b'{"errors":[]}', None, False),
    (400, b'{"errors":[{"code":"secret"}]}', None, False),
    (502, b"<html>", None, False),
])
async def test_an_error_keeps_its_number_and_not_its_text(
    cloudflare, http, answer, code, about_the_words
):
    response, _, _ = cloudflare
    response.status = http
    response.content.read = AsyncMock(return_value=answer)
    with pytest.raises(cf.CloudflareError) as caught:
        await cf.CloudflareImageProvider().generate(ImageProfile.QUICK, "library")
    assert (caught.value.http, caught.value.code) == (http, code)
    assert caught.value.about_the_words is about_the_words
    assert "secret" not in str(caught.value)


async def test_oversized_response_rejected(cloudflare, monkeypatch):
    monkeypatch.setattr(cf, "_MAX_RESPONSE_BYTES", 10)
    with pytest.raises(ProviderUnavailableError, match="too large"):
        await cf.CloudflareImageProvider().generate(ImageProfile.QUALITY, "library")


async def test_invalid_account_never_sends(cloudflare, monkeypatch):
    _, _, factory = cloudflare
    monkeypatch.setenv("CLOUDFLARE_ACCOUNT_ID", "bad/path")
    with pytest.raises(ProviderUnavailableError):
        await cf.CloudflareImageProvider().generate(ImageProfile.QUICK, "library")
    factory.assert_not_called()


@pytest.fixture
def pipeline(monkeypatch):
    monkeypatch.setenv("AI_ENABLED", "true")
    monkeypatch.setenv("AI_IMAGE_GENERATION_ENABLED", "true")
    monkeypatch.setenv("AI_IMAGE_GENERATION_TEST_GUILD_ID", "10")
    monkeypatch.setenv("AI_ADVENTURE_IMAGE_GENERATION_ENABLED", "false")
    policy = AsyncMock(return_value={"enabled": True})
    reserve = AsyncMock(return_value="reserved")
    settle = AsyncMock()
    monkeypatch.setattr(module.ai_db, "get_guild_policy", policy)
    monkeypatch.setattr(module.usage, "reserve", reserve)
    monkeypatch.setattr(module.usage, "settle", settle)
    moderator = SimpleNamespace(picture_verdict=AsyncMock(return_value=PictureVerdict.FINE))
    monkeypatch.setattr(module, "default_provider", lambda: moderator)
    gateway = module.ImageGateway()
    gateway._provider = SimpleNamespace(
        configured=lambda: True,
        generate=AsyncMock(return_value=GeneratedImage(b"pixels", "image/jpeg", "model")),
    )
    return gateway, policy, reserve, settle, moderator


def request(profile=ImageProfile.QUICK, *, guild=10, user=20, prompt="library"):
    return ImageRequest(123, guild, user, profile, prompt)


@pytest.mark.parametrize("profile", list(ImageProfile))
async def test_gateway_success_and_redaction(pipeline, profile):
    gateway, _, reserve, settle, moderator = pipeline
    req = request(profile, prompt="Library for someone@example.com")
    result = await gateway.execute(req)
    assert result.status == "success"
    assert result.image.data == b"pixels"
    reserve.assert_awaited_once_with(
        request_key="manual:123", guild_id=10, user_id=20, source="manual",
        profile=profile.value, cost=profile.reserved_tenths,
        limits=image_budget.current().limits("manual"),
    )
    settle.assert_awaited_once_with("manual:123", "success")
    args = gateway._provider.generate.await_args.args
    assert args[0] is profile
    assert "someone@example.com" not in args[1]
    assert moderator.picture_verdict.await_args_list[0].kwargs == {"text": args[1]}
    assert moderator.picture_verdict.await_args_list[1].kwargs == {
        "image_url": "data:image/jpeg;base64,cGl4ZWxz",
    }


@pytest.mark.parametrize("guild,user,prompt,status", [
    (None, 20, "library", "guild_restricted"),
    (11, 20, "library", "guild_restricted"),
    (10, 20, "  ", "invalid_prompt"),
    (10, 20, "x" * 2049, "invalid_prompt"),
])
async def test_admission_denies_before_any_external_call(pipeline, guild, user, prompt, status):
    gateway, policy, reserve, _, moderator = pipeline
    assert (await gateway.execute(request(guild=guild, user=user, prompt=prompt))).status == status
    policy.assert_not_awaited()
    reserve.assert_not_awaited()
    moderator.picture_verdict.assert_not_awaited()
    gateway._provider.generate.assert_not_awaited()


@pytest.mark.parametrize("flag", ["AI_ENABLED", "AI_IMAGE_GENERATION_ENABLED"])
async def test_global_kill_switch(pipeline, monkeypatch, flag):
    gateway, _, reserve, _, _ = pipeline
    monkeypatch.delenv(flag)
    assert (await gateway.execute(request())).status == "disabled"
    reserve.assert_not_awaited()


@pytest.mark.parametrize("status", ["busy", "duplicate", "daily_limit", "source_limit", "member_limit", "server_limit", "monthly_limit"])
async def test_quota_denials(pipeline, status):
    gateway, _, reserve, settle, moderator = pipeline
    reserve.return_value = status
    assert (await gateway.execute(request())).status == status
    moderator.picture_verdict.assert_not_awaited()
    settle.assert_not_awaited()


@pytest.mark.parametrize("failure", ["guild_off", "guild_error", "db_error"])
async def test_fail_closed_before_provider(pipeline, failure):
    gateway, policy, reserve, _, moderator = pipeline
    if failure == "guild_off":
        policy.return_value = None
    elif failure == "guild_error":
        policy.side_effect = RuntimeError("secret")
    else:
        reserve.side_effect = RuntimeError("secret")
    result = await gateway.execute(request())
    assert result.status == ("guild_ai_off" if failure == "guild_off" else "unavailable")
    moderator.picture_verdict.assert_not_awaited()


@pytest.mark.parametrize("verdicts,generated,status", [
    ([PictureVerdict.REFUSED], False, "blocked"),
    ([PictureVerdict.FINE, PictureVerdict.REFUSED], True, "blocked"),
    ([RuntimeError("secret")], False, "unavailable"),
    ([PictureVerdict.FINE, RuntimeError("secret")], True, "unavailable"),
])
async def test_prompt_and_output_moderation(pipeline, verdicts, generated, status):
    gateway, _, _, settle, moderator = pipeline
    moderator.picture_verdict.side_effect = verdicts
    result = await gateway.execute(request())
    assert result.image is None
    assert result.status == status
    assert bool(gateway._provider.generate.await_count) == generated
    settle.assert_awaited_once_with("manual:123", status)


async def test_provider_timeout_and_settlement_failure(pipeline):
    gateway, _, _, settle, _ = pipeline
    gateway._provider.generate.side_effect = asyncio.TimeoutError()
    assert (await gateway.execute(request())).status == "unavailable"
    settle.assert_awaited_once_with("manual:123", "unavailable")
    gateway._provider.generate.side_effect = None
    settle.side_effect = RuntimeError("db down")
    result = await gateway.execute(request())
    assert result.status == "unavailable"
    assert result.image is None


async def test_the_log_says_where_and_why_and_the_member_hears_it(pipeline, caplog):
    gateway, _, _, settle, moderator = pipeline
    gateway._provider.generate.side_effect = cf.CloudflareError(400, 3030)
    result = await gateway.execute(request())
    assert (result.status, result.refused) == ("unavailable", "maker")
    assert "at the picture maker: CloudflareError (Cloudflare HTTP 400 code 3030)" in caplog.text
    settle.assert_awaited_once_with("manual:123", "unavailable")

    gateway._provider.generate.side_effect = cf.CloudflareError(500, None)
    assert (await gateway.execute(request())).refused is None

    refusal = RuntimeError("secret")
    refusal.status_code = 403
    moderator.picture_verdict.side_effect = refusal
    await gateway.execute(request())
    assert "at the description check: RuntimeError (HTTP 403)" in caplog.text
    assert "secret" not in caplog.text


async def test_cancellation_stays_charged(pipeline):
    gateway, _, _, settle, _ = pipeline
    gateway._provider.generate.side_effect = asyncio.CancelledError()
    with pytest.raises(asyncio.CancelledError):
        await gateway.execute(request())
    settle.assert_awaited_once_with("manual:123", "unavailable")


async def test_regular_members_in_enabled_guilds(pipeline, monkeypatch):
    gateway, _, reserve, _, _ = pipeline
    monkeypatch.delenv("AI_IMAGE_GENERATION_TEST_GUILD_ID")
    assert (await gateway.execute(request(guild=11, user=21))).status == "success"
    assert reserve.await_args.kwargs["user_id"] == 21


async def test_adventure_source_is_separate_and_gated(pipeline, monkeypatch):
    gateway, _, reserve, settle, _ = pipeline
    req = AdventureImageRequest(10, 42, "forest", "scene", "A misty forest")
    assert (await gateway.execute_adventure(req)).status == "disabled"
    reserve.assert_not_awaited()
    monkeypatch.delenv("AI_ADVENTURE_IMAGE_GENERATION_ENABLED")  # it follows image generation
    assert (await gateway.execute_adventure(req)).status == "success"
    reserve.assert_awaited_once_with(
        request_key="adventure:10:42:forest:scene", guild_id=10, user_id=None,
        source="adventure", profile="quality", cost=1042,
        limits=image_budget.current().limits("adventure"),
    )
    settle.assert_awaited_once_with("adventure:10:42:forest:scene", "success")
    wrong = AdventureImageRequest(10, 42, "for:est", "scene", "A misty forest")
    assert (await gateway.execute_adventure(wrong)).status == "invalid_request"


async def test_usage_report_is_in_neurons(monkeypatch):
    monkeypatch.setattr(module.usage, "totals", AsyncMock(return_value={
        "today": 1618, "today_manual": 576, "today_adventure": 1042, "today_images": 2,
        "month": 27900, "month_images": 30,
    }))
    report = await module.image_usage_report()
    assert (report.today, report.today_manual, report.today_adventure) == (162, 58, 104)
    assert (report.month, report.today_images, report.month_images) == (2790, 2, 30)


async def test_two_slots_shared_between_sources(pipeline, monkeypatch):
    gateway, _, _, _, _ = pipeline
    monkeypatch.setenv("AI_ADVENTURE_IMAGE_GENERATION_ENABLED", "true")
    entered = asyncio.Queue()
    release = asyncio.Event()
    active = 0
    peak = 0

    async def generate(profile, prompt):
        nonlocal active, peak
        active += 1
        peak = max(peak, active)
        await entered.put(profile)
        await release.wait()
        active -= 1
        return GeneratedImage(b"pixels", "image/jpeg", "model")

    gateway._provider.generate.side_effect = generate
    first = asyncio.create_task(gateway.execute(request()))
    second = asyncio.create_task(gateway.execute_adventure(
        AdventureImageRequest(10, 42, "forest", "scene", "forest"),
    ))
    await asyncio.wait_for(entered.get(), 2)
    await asyncio.wait_for(entered.get(), 2)
    third = asyncio.create_task(gateway.execute(request(user=22)))
    await asyncio.sleep(0)
    assert entered.empty()
    assert gateway._queued == 3
    release.set()
    assert all(r.status == "success" for r in await asyncio.gather(first, second, third))
    assert peak == 2
    assert gateway._queued == 0


@pytest.mark.parametrize("flagged,score,allowed", [
    (False, 0.1, True), (True, 0.1, False), (False, 0.8, False),
])
async def test_strict_moderation(flagged, score, allowed):
    response = {"results": [{
        "flagged": flagged,
        "category_scores": {
            "sexual": score, "sexual/minors": 0.01,
            "violence": 0.01, "violence/graphic": 0.01,
        },
    }]}
    client = SimpleNamespace(moderations=SimpleNamespace(create=AsyncMock(return_value=response)))
    provider = OpenAIModerationProvider(client=client)
    for sent in ({"text": "library"}, {"image_url": "data:image/jpeg;base64,eA=="}):
        assert (await provider.picture_verdict(**sent) is PictureVerdict.FINE) == allowed


@pytest.mark.parametrize("response", [
    {}, {"results": [{}]},
    {"results": [{"flagged": False, "category_scores": {}}]},
])
async def test_malformed_moderation_fails_closed(response):
    client = SimpleNamespace(moderations=SimpleNamespace(create=AsyncMock(return_value=response)))
    with pytest.raises(ProviderUnavailableError):
        await OpenAIModerationProvider(client=client).picture_verdict(text="library")


async def test_real_sdk_moderation_score_aliases():
    """Pin slash-separated keys in the installed OpenAI Pydantic response."""
    from openai.types.moderation import CategoryScores
    from pydantic import BaseModel

    scores = CategoryScores.model_validate({
        field.alias or name: 0.01 for name, field in CategoryScores.model_fields.items()
    })

    class Verdict(BaseModel):
        flagged: bool
        category_scores: CategoryScores

    class Response(BaseModel):
        results: list[Verdict]

    response = Response(results=[Verdict(flagged=False, category_scores=scores)])
    client = SimpleNamespace(moderations=SimpleNamespace(create=AsyncMock(return_value=response)))
    assert await OpenAIModerationProvider(client=client).picture_verdict(text="library") is PictureVerdict.FINE


async def test_service_gateway_delegation(monkeypatch):
    execute = AsyncMock()
    monkeypatch.setattr(ai_gateway, "get_default_gateway", lambda: SimpleNamespace(execute_image=execute))
    req = request(ImageProfile.QUALITY)
    await ai_gateway.execute_image(req)
    execute.assert_awaited_once_with(req)


@pytest.mark.parametrize("profile",list(ImageProfile))
@pytest.mark.parametrize("refusal",["prompt","output",None])
async def test_meter_counts_real_http_and_safety_boundaries(monkeypatch,pipeline,cloudflare,profile,refusal):
    from core.runtime import usage
    events=[]
    monkeypatch.setattr(usage,"sink",events.append)
    gateway,_,reserve,settle,_ = pipeline
    gateway._provider=cf.CloudflareImageProvider()
    def verdict(phase):
        return {"results":[{"flagged":phase==refusal,"category_scores":{
          "sexual":0,"sexual/minors":0,"violence":0,"violence/graphic":0}}]}
    create=AsyncMock(side_effect=[verdict("prompt"),verdict("output")])
    moderator=OpenAIModerationProvider(client=SimpleNamespace(moderations=SimpleNamespace(create=create)))
    monkeypatch.setattr(module,"default_provider",lambda:moderator)
    result=await gateway.execute(request(profile,prompt="secret user prompt"))
    assert result.status==("blocked" if refusal else "success")
    assert reserve.await_count==settle.await_count==1
    assert {e.root for e in events}=={usage.discord_scope(123,10).root}
    calls=[e for e in events if e.kind=="provider"]
    assert calls[0].feature=="moderation.prompt"
    if refusal=="prompt":
        assert len(calls)==1 and calls[0].outcome=="blocked"
    else:
        assert len(calls)==3 and calls[1].provider=="cloudflare"
        assert calls[1].neuron_tenths==profile.reserved_tenths
        assert calls[2].feature=="moderation.output"
        assert calls[2].outcome==("blocked" if refusal else "ok")
    assert "secret" not in repr(events) and "data:image" not in repr(events)


async def test_retired_portrait_check_precedes_image_reservation(pipeline, monkeypatch):
    from dataclasses import replace
    from datetime import datetime, timezone

    from core.runtime.ai import routing
    from core.runtime.ai.gateway import AIGateway

    monkeypatch.setattr(routing, "_OPENAI_CUTOFF", datetime.min.replace(tzinfo=timezone.utc))
    fake, _, reserve, settle, moderator = pipeline
    gateway = AIGateway()
    gateway._image_gateway._provider = fake._provider
    result = await gateway.execute_image(replace(request(), character="a wizard"))
    assert result.status == "unavailable"
    reserve.assert_not_awaited()
    settle.assert_not_awaited()
    moderator.picture_verdict.assert_not_awaited()
    fake._provider.generate.assert_not_awaited()
    assert (await gateway.execute_image(request())).status == "success"
