#!/usr/bin/env python3
"""Build the control panel's stylesheet: ``dashboard/assets/app.css``.

    python3.10 scripts/build_dashboard_css.py

Run it after a template uses a new Tailwind class. Needs Node (``npx``); the running
site and CI do not. The first line of the result carries a fingerprint of every class
the templates use, and ``tests/unit/dashboard/test_app.py`` fails when it is behind.
"""

from __future__ import annotations

import hashlib
import re
import shutil
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
DASHBOARD = REPO_ROOT / "dashboard"
SOURCE = DASHBOARD / "assets" / "app.src.css"
TARGET = DASHBOARD / "assets" / "app.css"
CONFIG = DASHBOARD / "tailwind.config.js"
TAILWIND = "tailwindcss@3.4.17"

_CLASSES = re.compile(
    r"""class(?:Name)?\s*=\s*(?:"([^"]*)"|'([^']*)'|`([^`]*)`)|{% set \w+ = "([^"]*)" %}""",
)


def fingerprint() -> str:
    """Changes when a template uses other classes, or the source styles change."""
    used: set[str] = set()
    for page in sorted((DASHBOARD / "templates").glob("*.html")):
        for found in _CLASSES.findall(page.read_text(encoding="utf-8")):
            used.update(re.findall(r"[^\s'\"{}$?]+", " ".join(found)))
    sources = [p.read_text(encoding="utf-8") for p in (SOURCE, CONFIG)]
    return hashlib.sha256("\n".join([*sorted(used), *sources]).encode()).hexdigest()[
        :16
    ]


def main() -> int:
    npx = shutil.which("npx")
    if npx is None:
        print("npx not found: install Node to rebuild the stylesheet", file=sys.stderr)
        return 1
    built = subprocess.run(  # noqa: S603 - fixed command, no outside input
        [npx, "--yes", TAILWIND, "-c", str(CONFIG), "-i", str(SOURCE), "--minify"],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
    ).stdout
    TARGET.write_text(
        f"/* built by scripts/build_dashboard_css.py from {fingerprint()} */\n{built}",
        encoding="utf-8",
        newline="\n",
    )
    print(f"wrote {TARGET.relative_to(REPO_ROOT)} ({TARGET.stat().st_size} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
