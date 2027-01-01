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


async def test_removing_a_story_takes_the_pictures_of_every_level():
    from utils.db import adventure_stories as stories

    root = Path(__file__).resolve().parents[3] / "disbot/migrations"
    await pool.init()
    try:
        # 122 makes the tables that a removal looks at.
        for number in (122, 126, 128, 129):
            (sql,) = root.glob(f"{number}_*.sql")
            await pool.execute(sql.read_text(encoding="utf-8"))
        await stories.delete_for_guild(987)
        gone, kept = [await stories.insert(987, {"title": "x"}) for _ in range(2)]
        row = {"scene": "a", "mime": "image/jpeg", "model": "m", "fingerprint": "1", "image": b"x"}
        for key in (f"ai{gone}", f"ai{gone}:bold", f"ai{gone}:gentle", f"ai{kept}:bold"):
            await db.put(story=key, **row)
        async with pool.transaction() as conn:
            assert await stories.delete(987, gone, f"ai{gone}", conn=conn)
        for key in (f"ai{gone}", f"ai{gone}:bold", f"ai{gone}:gentle"):
            assert await db.get(key, "a", "1") is None
        assert await db.get(f"ai{kept}:bold", "a", "1") is not None
        await stories.delete_for_guild(987)
        assert await db.get(f"ai{kept}:bold", "a", "1") is None
    finally:
        await pool.close()
