"""Unit conversion and facing-page spread coordinate math for DesignCraft."""

from __future__ import annotations

PT_PER_INCH = 72.0
MM_PER_INCH = 25.4
PT_PER_MM = PT_PER_INCH / MM_PER_INCH


def mm_to_pt(mm: float) -> float:
    """Convert millimeters to PostScript points (72 pt = 25.4 mm)."""
    return round(mm * PT_PER_MM, 4)


def pt_to_mm(pt: float) -> float:
    """Convert PostScript points to millimeters."""
    return round(pt / PT_PER_MM, 4)


def page_to_spread_index(page_index_0based: int, facing_pages: bool) -> tuple[int, bool]:
    """Map a 0-based page index to (spread_index, is_right_side_of_spread).

    In DesignCraft with facingPages=True (startPage=1):
      - Page 0 (page 1, cover): spread 0, single page -> x offset = 0
      - Page 1 (page 2, inside front cover): spread 1, left page -> x offset = 0
      - Page 2 (page 3): spread 1, right page -> x offset = page_width_pt
      - Page 3 (page 4): spread 2, left page -> x offset = 0
      - Page 4 (page 5): spread 2, right page -> x offset = page_width_pt
      ...
    With facingPages=False:
      - Page k -> spread k, x offset = 0
    """
    if page_index_0based < 0:
        raise ValueError(f"page_index_0based must be >= 0, got {page_index_0based}")
    if not facing_pages:
        return page_index_0based, False
    if page_index_0based == 0:
        return 0, False
    spread_index = (page_index_0based + 1) // 2
    is_right_side = (page_index_0based % 2) == 0
    return spread_index, is_right_side


def page_to_spread_rect(
    page_index_0based: int,
    rect_mm: tuple[float, float, float, float],
    page_width_mm: float,
    facing_pages: bool,
) -> tuple[int, list[float]]:
    """Convert a page-relative rectangle in mm to (spread_index, [x0, y0, x1, y1] in pt)."""
    spread_index, is_right_side = page_to_spread_index(page_index_0based, facing_pages)
    x_offset_mm = page_width_mm if is_right_side else 0.0
    x0, y0, x1, y1 = rect_mm
    return spread_index, [
        mm_to_pt(x0 + x_offset_mm),
        mm_to_pt(y0),
        mm_to_pt(x1 + x_offset_mm),
        mm_to_pt(y1),
    ]
