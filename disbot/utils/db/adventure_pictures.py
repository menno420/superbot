"""CRUD primitives for ``adventure_pictures`` (migration 126).

The write boundary is ``services/adventure/illustrations.py``.
"""

from __future__ import annotations

from typing import Any

from utils.db import pool


async def get(story: str, scene: str, fingerprint: str) -> dict[str, Any] | None:
    """The picture of a scene, unless its words changed since it was made."""
    row = await pool.fetchone(
        """
        SELECT mime, model, image FROM adventure_pictures
         WHERE story=$1 AND scene=$2 AND fingerprint=$3
        """,
        (story, scene, fingerprint),
    )
    return dict(row) if row else None


async def put(
    *,
    story: str,
    scene: str,
    fingerprint: str,
    mime: str,
    model: str,
    image: bytes,
) -> None:
    await pool.execute(
        """
        INSERT INTO adventure_pictures (story, scene, fingerprint, mime, model, image)
        VALUES ($1, $2, $3, $4, $5, $6)
        ON CONFLICT (story, scene) DO UPDATE
           SET fingerprint=EXCLUDED.fingerprint, mime=EXCLUDED.mime,
               model=EXCLUDED.model, image=EXCLUDED.image, created_at=NOW()
        """,
        (story, scene, fingerprint, mime, model, image),
    )
