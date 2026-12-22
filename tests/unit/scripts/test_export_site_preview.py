"""The website's preview and demo server must say what the bot says today."""

from __future__ import annotations

import asyncio
import json

from scripts import export_site_preview as preview


def test_committed_preview_is_what_the_bot_answers():
    built, images = asyncio.run(preview.build_preview())
    committed = json.loads(preview.PREVIEW_JSON.read_text(encoding="utf-8"))
    assert json.loads(json.dumps(built)) == committed, (
        "stale: run python3.10 scripts/export_site_preview.py"
    )
    # The pictures differ a little per Pillow version, so only that they are there.
    assert images and all((preview.IMAGE_DIR / name).exists() for name in images)


def test_committed_demo_server_has_todays_settings():
    built = asyncio.run(preview.build_demo())
    committed = json.loads(preview.DEMO_JSON.read_text(encoding="utf-8"))
    assert json.loads(json.dumps(built)) == committed, (
        "stale: run python3.10 scripts/export_site_preview.py"
    )
