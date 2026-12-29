"""Keep the v2 install guide aligned with the private Discord entry screen."""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]


def test_start_offers_the_low_permission_route_and_real_return_controls():
    source = (ROOT / "botsite/site/v2/app.js").read_text(encoding="utf-8")
    guide = source.split("function viewStart()", 1)[1].split("</section>", 1)[0]
    assert "ADD_URL" in guide and "/setup" in guide
    assert "Leave <strong>Administrator</strong> unchecked" in guide
    access = (ROOT / "disbot/views/setup/access.py").read_text(encoding="utf-8")
    for label in ("Use as is", "Use existing only", "Review permissions", "Resume setup"):
        assert label in guide
        assert f'_Button("{label}",' in access
