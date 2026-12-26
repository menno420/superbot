"""Progress in text: one bar, one rounding rule.

Full only when it is full, and at least one cell once it has started. The bar
never stands alone: the two numbers are always next to it.
"""

from __future__ import annotations

FULL, EMPTY = "▰", "▱"


def filled_cells(current: float, maximum: float, width: int) -> int:
    """How many of *width* cells to fill."""
    if maximum <= 0 or current <= 0:
        return 0
    if current >= maximum:
        return width
    return max(1, min(width - 1, round(current / maximum * width)))


def bar(
    current: float,
    maximum: float,
    width: int = 10,
    *,
    fill: str = FULL,
    empty: str = EMPTY,
) -> str:
    cells = filled_cells(current, maximum, width)
    return fill * cells + empty * (width - cells)


def count_bar(done: int, total: int) -> str:
    """``▰▰▰▱▱ 3 of 5``: a cell for each when there are few, else ten."""
    return f"{bar(done, total, min(total, 10))} {done} of {total}".strip()


def percent(current: float, maximum: float) -> str:
    """``50%``, and never 0% once started or 100% before the end."""
    if maximum <= 0 or current <= 0:
        return "0%"
    if current >= maximum:
        return "100%"
    share = current / maximum
    if share < 0.01:
        return "<1%"
    if share > 0.99:
        return ">99%"
    return f"{share:.0%}"


__all__ = ["bar", "count_bar", "filled_cells", "percent"]
