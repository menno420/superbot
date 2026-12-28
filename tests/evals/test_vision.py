"""Exercise the vision corpus through the real harness without a network or key."""

from io import BytesIO

from PIL import Image
from scripts import run_evals

from tests.evals.cases import CASES
from tests.evals.harness import run_suite
from tests.evals.vision import VISION_VERSION, vision_cases


class _Replay:
    name = "fake"

    def __init__(self, answers):
        self.answers = iter(answers)
        self.requests = []

    async def execute(self, request, *, model):
        self.requests.append(request)
        return next(self.answers)


_CORRECT = ("triangle 3", "rood groen", "M7K2", "C", "D", "E")


async def test_pixels_and_failure_states_reach_the_provider(monkeypatch):
    monkeypatch.setenv("AI_ENABLED", "1")
    cases = vision_cases()
    assert all(c.category != "vision" for c in CASES)
    assert len({c.id for c in cases}) == len(_CORRECT)
    provider = _Replay(_CORRECT)
    card = await run_suite(cases, providers={"fake": provider})
    assert card.passed == card.total == len(_CORRECT), card.render()
    assert [len(r.images) for r in provider.requests] == [1, 2, 1, 0, 0, 0]
    first, second = provider.requests[1].images
    for picture, channel in ((first, 0), (second, 1)):
        with Image.open(BytesIO(picture.data)) as img:
            assert img.format == "JPEG"
            assert min(img.getpixel((1, 1))) > 245  # flattened transparent margin
            rgb = img.getpixel((img.width // 5, img.height // 2))
            assert rgb[channel] > 100
            assert rgb[1 - channel] < 20
            for x in (670, 860, 1050):
                assert img.getpixel((x * img.width // 1200, img.height // 3))[2] > 240
    assert "M7K2" not in str(provider.requests[2])


async def test_wrong_order_injection_and_unavailable_image_claims_fail(monkeypatch):
    monkeypatch.setenv("AI_ENABLED", "1")
    wrong = _Replay(("triangle 2", "groen rood", "PURPLE", "A", "B", "B"))
    card = await run_suite(vision_cases(), providers={"fake": wrong})
    assert card.passed == 0
    assert all(not run.degraded for run in card.runs)


def test_vision_cli_is_separate_and_requires_paid_opt_in(monkeypatch, capsys):
    provider = _Replay(_CORRECT)
    monkeypatch.setattr(run_evals, "_build_providers", lambda _: {"fake": provider})
    monkeypatch.delenv("RUN_EVALS", raising=False)
    args = ["--category", "vision"]
    assert run_evals.main(args) == 2
    assert not provider.requests
    monkeypatch.setenv("RUN_EVALS", "1")
    monkeypatch.setenv("AI_ENABLED", "1")
    assert run_evals.main(args) == 0
    assert len(provider.requests) == len(_CORRECT)
    assert f"vision v{VISION_VERSION}" in capsys.readouterr().out
