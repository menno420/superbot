"""Fighting styles must survive both manifest and procedural rendering."""

import pytest

from utils import character_render as render
from utils import equipment


@pytest.mark.parametrize(
    "slot, style, original",
    [
        (equipment.WEAPON, "staff", "sword"),
        (equipment.WEAPON, "bow", "sword"),
        (equipment.CHESTPLATE, "robe", "chestplate"),
    ],
)
def test_style_has_its_own_sprite_and_fallback(tmp_path, slot, style, original):
    pytest.importorskip("PIL")
    manifest = {"families": {original: {"tiers": {"iron": "old.png"}}}}
    item = f"iron {style}"
    assert render.sprite_filename(item, manifest) == f"{style}_iron.png"
    manifest["families"][style] = {"tiers": {"iron": "custom.png"}}
    assert render.sprite_filename(item, manifest) == "custom.png"

    def image(name):
        return render.render_character_for({slot: name}, asset_dir=str(tmp_path))

    result = image(item)
    assert result and result != image(f"iron {original}")
    if style == "bow":
        assert result != image("iron staff")
