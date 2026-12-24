"""The rows of adventure_pictures on a real database."""

import os
from pathlib import Path

import pytest

from utils.db import adventure_pictures as db
from utils.db import pool

pytestmark = pytest.mark.skipif(
    not os.environ.get("DATABASE_URL"), reason="DATABASE_URL unset — real-Postgres test",
)


async def test_one_picture_for_each_scene_and_only_for_its_words():
    await pool.init()
    try:
        sql = Path(__file__).resolve().parents[3] / "disbot/migrations/126_adventure_pictures.sql"
        await pool.execute(sql.read_text(encoding="utf-8"))
        await pool.execute("DELETE FROM adventure_pictures WHERE story='test'")
        row = {"story": "test", "scene": "a", "mime": "image/jpeg", "model": "m"}
        await db.put(**row, fingerprint="1", image=bytes(range(256)))
        assert await db.get("test", "a", "1") == {
            "mime": "image/jpeg", "model": "m", "image": bytes(range(256)),
        }
        assert await db.get("test", "a", "2") is None
        await db.put(**row, fingerprint="2", image=b"new")
        assert (await db.get("test", "a", "2"))["image"] == b"new"
        assert await db.get("test", "a", "1") is None
        await pool.execute("DELETE FROM adventure_pictures WHERE story='test'")
    finally:
        await pool.close()
