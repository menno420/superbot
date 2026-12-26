"""Mock-up charts for docs/planning/visual-experience-plan-2026-12-26.md.

Run: python charts.py <path to disbot> <output folder>. Uses SuperBot's own card
engine; the numbers are example data. Not part of the bot.
"""

import sys
from pathlib import Path

sys.path.insert(0, sys.argv[1])
from utils.card_render import get_theme, new_canvas  # noqa: E402

OUT = sys.argv[2]
OK, PART, BAD = (43, 154, 120), (184, 146, 26), (207, 63, 102)
BG = (24, 25, 31)


def base(w, h, title, sub):
    c = new_canvas(w, h, get_theme("midnight"))
    c.text((40, 34), title, size=36, bold=True)
    c.text((40, 84), sub, size=22, color=(183, 185, 209))
    return c


def block(c, box, col, radius=5):
    """Blocked is hollow, so the picture also reads without colour."""
    c.panel(box, radius=radius, fill=BG if col == BAD else col, outline=col, width=3)


def seg(c, x, y, w, h, parts):
    parts = [p for p in parts if p[0]]
    total, gap, pos = sum(n for n, _ in parts), 5, x
    for i, (n, col) in enumerate(parts):
        last = i == len(parts) - 1
        width = x + w - pos if last else max(14, round((w - gap) * n / total))
        block(c, (pos, y, pos + width, y + h), col)
        pos += width + gap


def legend(c, y, items):
    x = 40
    for label, col in items:
        block(c, (x, y, x + 20, y + 20), col, 4)
        c.text((x + 30, y - 3), label, size=21)
        x += 60 + int(c.draw.textlength(label, font=c.font(21)))


c = base(1000, 470, "Server check", "Settings saved is not the same as working")
for i, (label, value, parts) in enumerate(
    [
        ("Settings saved", "6 of 6", [(6, OK)]),
        ("Working fully", "5 of 6", [(5, OK), (1, PART)]),
        ("Channels I can filter", "1 of 28", [(1, OK), (27, BAD)]),
    ]
):
    y = 150 + i * 82
    c.text((40, y), label, size=26, bold=True)
    seg(c, 360, y + 2, 440, 30, parts)
    c.text((960, y + 16), value, size=28, bold=True, anchor="rm")
legend(c, 414, [("Works", OK), ("Partly works", PART), ("No access", BAD)])
Path(OUT, "server-check.png").write_bytes(c.to_png())

c = base(1000, 560, "Where can I remove spam?", "Text channels by category")
rows = [
    ("Community", 7, 1),
    ("Gaming", 6, 0),
    ("Events", 4, 0),
    ("Activities", 4, 0),
    ("Support", 3, 0),
    ("Staff", 3, 0),
    ("No category", 1, 0),
]
assert (sum(r[1] for r in rows), sum(r[2] for r in rows)) == (28, 1)
for i, (label, n, k) in enumerate(rows):
    y = 138 + i * 50
    c.text((40, y), label, size=25)
    for j in range(n):
        block(c, (300 + j * 62, y, 354 + j * 62, y + 32), OK if j < k else BAD, 6)
    c.text((960, y + 16), f"{k} of {n}", size=25, bold=True, anchor="rm")
legend(c, 508, [("I can filter here", OK), ("Missing permission", BAD)])
Path(OUT, "coverage.png").write_bytes(c.to_png())
