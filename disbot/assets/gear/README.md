# Gear sprite pack — drop zone

The paper-doll compositor (`disbot/utils/character_render.py`, V-16) renders
from this directory. `scripts/gen_gear_sprites.py` draws every PNG
(deterministic, rerunnable). **The owner's original PNG pack replaces them
file-for-file**: same names, drop them in, next render uses them; no code
change.

| File | Used for |
|---|---|
| `base_character.png` | The base doll every item is drawn onto (400×600, reference 200×300) |
| `scene_0.png` | The background: the mine |
| `scene_1.png` to `scene_3.png` | The background per Home level |
| `{family}_{tier}.png` | One set item, e.g. `sword_diamond.png`, `boots_gold.png` |
| `{family}.png` | The untiered starter of a set family (`sword.png`, `shield.png`) |
| `{item_name}.png` (spaces → `_`) | Any other gear, e.g. `iron_pickaxe.png`, `torch.png` |
| `manifest.json` | The layout authority — anchors/scales/palettes. Stays when sprites are replaced |

Families: `sword`, `shield`, `helmet`, `chestplate`, `leggings`, `boots`.
Tiers: `bronze`, `iron`, `silver`, `gold`, `diamond` (= `utils/equipment.py`
`TIER_ORDER`).

**Manifest semantics (the compositor's contract):** each family's `anchor`
is the sprite's centre on the 200×300 reference doll; `scale × 256` is the
square box (reference px) the sprite is drawn in. Tool, light and charm have
no manifest entry; theirs is `DEFAULT_LAYOUT` in the compositor. Tune layout
by editing `FAMILIES` in the generator and re-running it (it rewrites the
manifest + sprites together), or by editing `manifest.json`
directly once the real pack is in. Any sprite that is missing or unreadable
falls back to a procedural placeholder shape in the tier's palette colour —
partial packs are fine.
